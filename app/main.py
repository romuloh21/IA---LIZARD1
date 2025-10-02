# app/main.py
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel
from dotenv import load_dotenv
import os
from uuid import uuid4
from datetime import date

# === IMPORTS (use um único caminho para cada módulo) ===
from tools import sql as sqltools            # tools/sql.py
from core.rag import get_retriever           # core/rag.py (revisado)
from core.planner_light import intent, period, category  # suas funções de planner

from langchain_ollama import OllamaLLM
from langchain_core.prompts import ChatPromptTemplate

# === CONFIG ===
load_dotenv()
CHAT_MODEL = os.getenv("OLLAMA_CHAT_MODEL", "llama3.2")


app = FastAPI(title="Finance IA API", version="0.1.0")

# === MODELOS ===
class ChatInput(BaseModel):
    pergunta: str
    conversa_id: str | None = None
    user_id: str | None = None   # opcional no body; header tem prioridade

# === DIAGNÓSTICOS UTÉIS ===
@app.post("/__diag/echo")
def diag_echo(body: dict | None = None, x_user_id: str | None = Header(None, alias="X-User-Id")):
    return {"got_header": x_user_id, "got_body": body}

@app.get("/health")
def health():
    return {"ok": True}

# === LLM para RAG textual (NUNCA para números) ===
_llm = OllamaLLM(model=CHAT_MODEL)
_prompt = ChatPromptTemplate.from_template(
    "Você é um assistente financeiro. NÃO invente números.\n"
    "Use apenas o contexto abaixo e sua analise para responder em texto.\n\n"
    "Contexto:\n{context}\n\nPergunta:\n{question}"
)


def llm_text_only(question: str, context: str) -> str:
    chain = _prompt | _llm
    resp = chain.invoke({"context": context, "question": question})
    return resp.content if hasattr(resp, "content") else str(resp)

# === HISTÓRICO (no-op por enquanto) ===
def salvar_mensagem(conversa_id: str | None, pergunta: str, resposta: str) -> str:
    return conversa_id or str(uuid4())

# === /chat (ÚNICO ENDPOINT) ===
@app.post("/chat")
def chat(body: ChatInput, x_user_id: str | None = Header(None, alias="X-User-Id")):
    pergunta = (body.pergunta or "").strip()
    if not pergunta:
        raise HTTPException(status_code=400, detail="Campo 'pergunta' é obrigatório.")

    # user_id obrigatório (header tem prioridade)
    user_id = (x_user_id or body.user_id or "").strip()
    if not user_id:
        raise HTTPException(status_code=400, detail="Informe X-User-Id (header) ou user_id (corpo).")

    # --- Planner ---
    it = intent(pergunta)
    dfrom, dto = period(pergunta)

    # Camada 1: Respostas prontas para meta-perguntas
    if it == "meta_question":
        txt = "Eu sou seu assistente financeiro pessoal. Posso te ajudar a consultar seus últimos gastos, listar transações e somar despesas por categoria."
        cid = salvar_mensagem(body.conversa_id, pergunta, txt)
        return {"resposta": txt, "conversa_id": cid, "meta": {"intent": it, "tool": "hardcoded"}}

    # Camada 2: Tools SQL (sem alteração)
    if it == "last_transaction":
        row = sqltools.last_transaction(user_id)
        if not row:
            return {"resposta": "Não encontrei lançamentos para você ainda.",
                    "meta": {"intent": it, "tool": "sql", "rows": 0}}
        txt = f'Seu último lançamento foi {row["data"]}: "{row["descricao"]}" ({row["categoria"]}), R$ {row["valor"]:.2f}.'
        cid = salvar_mensagem(body.conversa_id, pergunta, txt)
        return {"resposta": txt, "conversa_id": cid,
                "meta": {"intent": it, "tool": "sql", "rows": 1}}

    if it == "list_transactions":
        rows = sqltools.list_transactions(user_id, dfrom, dto)
        resumo = "\n".join([f"- {r['data']} {r['descricao']} R${float(r['valor']):.2f} ({r['categoria']})"
                            for r in rows[:5]]) or "Sem transações no período."
        txt = f"Encontrei {len(rows)} transações de {dfrom} a {dto}.\n{resumo}"
        cid = salvar_mensagem(body.conversa_id, pergunta, txt)
        return {"resposta": txt, "conversa_id": cid,
                "meta": {"intent": it, "tool": "sql", "periodo": [str(dfrom), str(dto)], "qtd": len(rows)}}

    if it == "sum_by_category":
        cat = category(pergunta) or "alimentacao"
        total = sqltools.sum_by_category(user_id, cat, dfrom, dto)
        txt = f"No período {dfrom} a {dto}, em {cat} o total foi R$ {total:.2f}."
        cid = salvar_mensagem(body.conversa_id, pergunta, txt)
        return {"resposta": txt, "conversa_id": cid,
                "meta": {"intent": it, "tool": "sql", "periodo": [str(dfrom), str(dto)], "categoria": cat, "valor": total}}

    if it == "need_category":
        txt = "Preciso da categoria e período. Ex.: 'Quanto gastei em alimentação nos últimos 30 dias?'"
        cid = salvar_mensagem(body.conversa_id, pergunta, txt)
        return {"resposta": txt, "conversa_id": cid, "meta": {"intent": it}}

    # Camadas 3 e 4: RAG com fallback para LLM Generalista.
    # Este bloco é o "default" se nenhuma Tool acima for acionada.
    
    # 1. Tenta buscar contexto financeiro (RAG)
    retriever = get_retriever(k=6, user_id=user_id, threshold=None) # Lembre-se de reativar o threshold em produção
    docs = retriever.get_relevant_documents(pergunta)

    if docs:
        # 2. Se achou contexto, responde com base nele (RAG)
        ctx = "\n".join(d.page_content for d in docs)
        answer = llm_text_only(pergunta, ctx)
        cid = salvar_mensagem(body.conversa_id, pergunta, answer)
        return {"resposta": answer, "conversa_id": cid, "meta": {"intent": it, "tool": "rag", "rag_hits": len(docs)}}
    else:
        # 3. Se NÃO achou contexto, usa o LLM como assistente geral (Fallback)
        general_prompt = ChatPromptTemplate.from_template(
            "Você é um assistente financeiro prestativo. Responda à pergunta do usuário de forma geral, sem inventar dados financeiros específicos pois você não tem acesso a eles.\n\nPergunta: {question}"
        )
        chain = general_prompt | _llm
        resp = chain.invoke({"question": pergunta})
        answer = resp.content if hasattr(resp, 'content') else str(resp)

        cid = salvar_mensagem(body.conversa_id, pergunta, answer)
        return {"resposta": answer, "conversa_id": cid, "meta": {"intent": it, "tool": "llm_general", "rag_hits": 0}}

# O restante do arquivo continua igual
def _d(s: str) -> date:
    return date.fromisoformat(s)

@app.get("/__tool/last")
def __tool_last(user: str):
    row = sqltools.last_transaction(user)
    return {"ok": bool(row), "row": row}

@app.get("/__tool/list")
def __tool_list(user: str, dfrom: str, dto: str, limit: int = 20):
    rows = sqltools.list_transactions(user, _d(dfrom), _d(dto), limit=limit)
    # devolve um resumo curto para inspeção
    head = rows[:min(len(rows), 5)]
    return {"count": len(rows), "rows_head": head}

@app.get("/__tool/sum")
def __tool_sum(user: str, cat: str, dfrom: str, dto: str):
    total = sqltools.sum_by_category(user, cat, _d(dfrom), _d(dto))
    return {"total": total}
