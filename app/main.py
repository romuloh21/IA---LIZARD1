"""
Arquivo Principal da API FastAPI.
Ponto de entrada para todas as requisições de chat.
Orquestra o planner, as tools e os modelos de linguagem.
"""
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel
from dotenv import load_dotenv
import os
from uuid import uuid4
from datetime import date

# === IMPORTS DOS MÓDULOS DO PROJETO ===
from tools import sql as sqltools
from core.rag import get_retriever
from core.planner_light import intent, period, category

# === IMPORTS DE IA (LANGCHAIN) ===
from langchain_ollama import OllamaLLM
from langchain_core.prompts import ChatPromptTemplate
from tools.date_tool import extract_comparison_periods
# === CONFIGURAÇÃO INICIAL ===
load_dotenv()
CHAT_MODEL = os.getenv("OLLAMA_CHAT_MODEL", "llama3.2")

app = FastAPI(
    title="Finance IA API",
    version="0.1.0",
    description="API para um assistente financeiro com IA."
)

# === MODELOS DE DADOS (PYDANTIC) ===
class ChatInput(BaseModel):
    pergunta: str
    conversa_id: str | None = None
    user_id: str | None = None  # Opcional no body; header tem prioridade

# === ROTA DE HEALTH CHECK ===
@app.get("/health", tags=["Diagnósticos"])
def health():
    return {"status": "ok"}

# === SETUP DO LLM PARA RAG ===
# Usado apenas quando a resposta precisa ser gerada textualmente a partir de um contexto.
_llm = OllamaLLM(model=CHAT_MODEL)
_prompt_rag = ChatPromptTemplate.from_template(
    "Você é um assistente financeiro. Responda à pergunta do usuário de forma concisa "
    "baseando-se estritamente no contexto fornecido. Não invente números ou informações.\n\n"
    "Contexto:\n{context}\n\nPergunta:\n{question}"
)
_chain_rag = _prompt_rag | _llm

def llm_text_only(question: str, context: str) -> str:
    resp = _chain_rag.invoke({"context": context, "question": question})
    return resp.content if hasattr(resp, "content") else str(resp)


# === FUNÇÃO PLACEHOLDER PARA HISTÓRICO ===
def salvar_mensagem(conversa_id: str | None, pergunta: str, resposta: str) -> str:
    """(Placeholder) Em uma versão futura, salvaria a troca no banco de dados."""
    print(f"Histórico salvo (simulação): {pergunta} -> {resposta}")
    return conversa_id or str(uuid4())


# === HELPERS ===
PT_MONTHS = {
    1: "Janeiro", 2: "Fevereiro", 3: "Março", 4: "Abril", 5: "Maio", 6: "Junho",
    7: "Julho", 8: "Agosto", 9: "Setembro", 10: "Outubro", 11: "Novembro", 12: "Dezembro"
}

def format_date_pt(d: date) -> str:
    """Formata uma data para 'Mês de Ano' em português de forma segura."""
    return f"{PT_MONTHS[d.month]} de {d.year}"

# === ENDPOINT PRINCIPAL DO CHAT ===
@app.post("/chat", tags=["Chat"])
def chat(body: ChatInput, x_user_id: str | None = Header(None, alias="X-User-Id")):
    pergunta = (body.pergunta or "").strip()
    if not pergunta:
        raise HTTPException(status_code=400, detail="O campo 'pergunta' é obrigatório.")

    user_id = (x_user_id or body.user_id or "").strip()
    if not user_id:
        raise HTTPException(status_code=400, detail="É necessário informar o X-User-Id (header) ou user_id (corpo).")

    # --- Orquestração ---
    # 1. O planner identifica a intenção e o período para TODAS as perguntas.
    it = intent(pergunta)
    dfrom, dto = period(pergunta)

    # --- Camada 1: Respostas diretas (Hardcoded) ---
    if it == "meta_question":
        txt = "Eu sou seu assistente financeiro. Posso listar suas transações, somar gastos por categoria e mostrar seus maiores gastos em um período."
        cid = salvar_mensagem(body.conversa_id, pergunta, txt)
        return {"resposta": txt, "conversa_id": cid, "meta": {"intent": it, "tool": "hardcoded"}}
    
    elif it == "compare_periods":
        # Passo A: Usar a ferramenta especializada para extrair os dois períodos
        period1, period2 = extract_comparison_periods(pergunta)

        if not period1 or not period2:
            txt = "Não consegui entender os dois períodos que você quer comparar. Tente algo como 'compare os gastos de julho com agosto'."
            cid = salvar_mensagem(body.conversa_id, pergunta, txt)
            return {"resposta": txt, "conversa_id": cid, "meta": {"intent": it, "tool": "planner_error"}}

        # Passo B: Extrair a categoria (ou usar 'todas' como padrão)
        cat = category(pergunta) or "todas"
        
        # Passo C: Chamar a ferramenta SQL duas vezes
        if cat == "todas":
            total1 = sqltools.sum_total(user_id, period1[0], period1[1])
            total2 = sqltools.sum_total(user_id, period2[0], period2[1])
            cat_text = "os gastos totais"
        else:
            total1 = sqltools.sum_by_category(user_id, cat, period1[0], period1[1])
            total2 = sqltools.sum_by_category(user_id, cat, period2[0], period2[1])
            cat_text = f"os gastos com {cat}"
            
        # Passo D: Calcular a diferença e formatar uma resposta útil
        p1_label = f"{period1[0].strftime('%B de %Y')}" # Ex: "Julho de 2025"
        p2_label = f"{period2[0].strftime('%B de %Y')}"
        
        diff = abs(total1) - abs(total2)
        
        if diff > 0:
            comp_text = f"um aumento de R$ {diff:.2f}"
        elif diff < 0:
            comp_text = f"uma redução de R$ {abs(diff):.2f}"
        else:
            comp_text = "o mesmo valor"

        txt = (
            f"Comparando {cat_text}:\n"
            f"- Em {p1_label}: R$ {abs(total1):.2f}\n"
            f"- Em {p2_label}: R$ {abs(total2):.2f}\n\n"
            f"Isso representa {comp_text}."
        )
        
        cid = salvar_mensagem(body.conversa_id, pergunta, txt)
        return {"resposta": txt, "conversa_id": cid, "meta": {"intent": it, "tool": "sql_comparison"}}
    

    # --- Camada 2: Ferramentas SQL (Lógica Determinística) ---
    # Camada 2: Ferramentas SQL (Lógica Determinística)
    elif it == "compare_periods":
        period1, period2 = extract_comparison_periods(pergunta)

        if not period1 or not period2:
            txt = "Não consegui entender os dois períodos que você quer comparar. Tente 'compare julho com agosto'."
            # ... (retorno de erro)
        else:
            cat = category(pergunta) or "todas"
            
            if cat == "todas":
                total1 = sqltools.sum_total(user_id, period1[0], period1[1])
                total2 = sqltools.sum_total(user_id, period2[0], period2[1])
                cat_text = "os gastos totais"
            else:
                total1 = sqltools.sum_by_category(user_id, cat, period1[0], period1[1])
                total2 = sqltools.sum_by_category(user_id, cat, period2[0], period2[1])
                cat_text = f"os gastos com {cat}"
            
            # **MELHORIA AQUI**: Usando a função segura de formatação de data
            p1_label = format_date_pt(period1[0])
            p2_label = format_date_pt(period2[0])
            
            diff = abs(total1) - abs(total2)
            
            if diff > 0:
                comp_text = f"um aumento de R$ {diff:.2f}"
            elif diff < 0:
                comp_text = f"uma redução de R$ {abs(diff):.2f}"
            else:
                comp_text = "o mesmo valor"

            txt = (f"Comparando {cat_text}:\n"
                   f"- Em {p1_label}: R$ {abs(total1):.2f}\n"
                   f"- Em {p2_label}: R$ {abs(total2):.2f}\n\n"
                   f"Isso representa {comp_text}.")
        
        cid = salvar_mensagem(body.conversa_id, pergunta, txt)
        return {"resposta": txt, "conversa_id": cid, "meta": {"intent": it, "tool": "sql_comparison"}}

    elif it == "last_transaction":
        row = sqltools.last_transaction(user_id)
        if not row:
            txt = "Não encontrei lançamentos para você ainda."
        else:
            txt = f'Seu último lançamento foi {row["data"]}: "{row["descricao"]}" ({row["categoria"]}), R$ {row["valor"]:.2f}.'
        
        cid = salvar_mensagem(body.conversa_id, pergunta, txt)
        return {"resposta": txt, "conversa_id": cid, "meta": {"intent": it, "tool": "sql", "rows": 1 if row else 0}}

    elif it == "list_transactions":
        rows = sqltools.list_transactions(user_id, dfrom, dto)
        if not rows:
            txt = f"Não encontrei transações no período de {dfrom} a {dto}."
        else:
            resumo = "\n".join([f"- {r['data']} {r['descricao']} R${float(r['valor']):.2f} ({r['categoria']})" for r in rows[:5]])
            txt = f"Encontrei {len(rows)} transações de {dfrom} a {dto}.\nAs mais recentes são:\n{resumo}"
        
        cid = salvar_mensagem(body.conversa_id, pergunta, txt)
        return {"resposta": txt, "conversa_id": cid, "meta": {"intent": it, "tool": "sql", "periodo": [str(dfrom), str(dto)], "qtd": len(rows)}}

    elif it == "sum_by_category":
        cat = category(pergunta) or "geral" # Default para "geral" se nenhuma categoria for encontrada
        if cat == "geral":
            txt = "Por favor, especifique uma categoria para a soma. Ex: 'quanto gastei com alimentação?'"
        else:
            total = sqltools.sum_by_category(user_id, cat, dfrom, dto)
            txt = f"No período {dfrom} a {dto}, seus gastos com {cat} foram R$ {abs(total):.2f}."
        
        cid = salvar_mensagem(body.conversa_id, pergunta, txt)
        return {"resposta": txt, "conversa_id": cid, "meta": {"intent": it, "tool": "sql", "periodo": [str(dfrom), str(dto)], "categoria": cat}}

    elif it == "sum_total":
        total = sqltools.sum_total(user_id, dfrom, dto)
        txt = f"No período {dfrom} a {dto}, o total de despesas foi R$ {abs(total):.2f}."
        cid = salvar_mensagem(body.conversa_id, pergunta, txt)
        return {"resposta": txt, "conversa_id": cid, "meta": {"intent": it, "tool": "sql", "periodo": [str(dfrom), str(dto)], "categoria": "todas"}}

    elif it == "need_category":
        txt = "Preciso de mais detalhes. Para somar gastos, por favor, me diga a categoria. Ex.: 'Quanto gastei com lazer nos últimos 30 dias?'"
        cid = salvar_mensagem(body.conversa_id, pergunta, txt)
        return {"resposta": txt, "conversa_id": cid, "meta": {"intent": it}}
    
    # --- Camada 3: RAG (Busca Semântica) e Fallback ---
    # Este bloco é o "default" se nenhuma Tool acima for acionada (ex: intent 'rag_text')
    retriever = get_retriever(k=6, user_id=user_id)
    docs = retriever.get_relevant_documents(pergunta)

    if docs:
        # Se encontrou documentos relevantes, usa o RAG para uma resposta contextual.
        ctx = "\n".join(d.page_content for d in docs)
        answer = llm_text_only(pergunta, ctx)
        cid = salvar_mensagem(body.conversa_id, pergunta, answer)
        return {"resposta": answer, "conversa_id": cid, "meta": {"intent": it, "tool": "rag", "rag_hits": len(docs)}}
    else:
        # Se não encontrou NADA, usa um LLM genérico como último recurso.
        # (Este prompt pode ser melhorado para dar respostas mais seguras)
        answer = "Desculpe, não encontrei informações sobre isso em seus dados financeiros e não tenho a resposta para essa pergunta."
        cid = salvar_mensagem(body.conversa_id, pergunta, answer)
        return {"resposta": answer, "conversa_id": cid, "meta": {"intent": it, "tool": "fallback", "rag_hits": 0}}
