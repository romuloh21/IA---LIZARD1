"""
Arquivo Planner: Define a intenção e extrai entidades (período, categoria) da pergunta do usuário.
"""
import re
from datetime import date, timedelta

# Ferramenta especializada para extrair períodos de meses específicos (ex: "em julho")
from tools.date_tool import extract_period_from_month

# --- Constantes de Expressões Regulares (RegEx) ---

NUM_WORDS   = r"(quanto|total|soma|gastei|gastos|m[eé]dia)"
CAT_WORDS   = r"(aliment|mercad|lazer|assin|transporte|sa[uú]de|educa[cç][aã]o)"
LIST_WORDS  = r"(listar|lista|mostra|mostrar)"
LAST_WORDS  = r"(últim|ultimo|mais\s+recente|recente)"
TX_WORDS    = r"(gasto|despesa|lan[cç]amento|compra|transa[cç][aã]o)"
META_WORDS  = r"(quem é você|sua fun[cç][aã]o|o que (voce|vc) faz|ajuda|help)"
TOTAL_WORDS = r"(total|geral|tudo|no\s+total|no\s+geral)"
TOP_WORDS   = r"(maiores?|top|principais|onde mais)"
COMPARE_WORDS = r"\b(compara[r]?|compare|vs|contra)\b"


# --- Funções do Planner ---

def intent(q: str) -> str:
    """
    Analisa a pergunta e retorna uma string representando a intenção do usuário.
    A ordem das verificações é importante: das mais específicas para as mais genéricas.
    """
    s = (q or "").lower().strip()

    # Intenção 0: Meta-perguntas
    if re.search(META_WORDS, s):
        return "meta_question"
    
    # Intenção 1: Ranking (ex: "top 5 gastos") - bem específica
    if re.search(TOP_WORDS, s):
        return "get_top_categories"
    
    # Intenção 1b: Comparar períodos (ex: "compare julho e agosto")
    if re.search(COMPARE_WORDS, s):
        return "compare_periods"


    # Intenção 2: Listar transações
    if re.search(LIST_WORDS, s) and re.search(TX_WORDS, s):
        return "list_transactions"

    # Intenção 3: Soma total (contém palavras como "total" e "geral")
    if re.search(NUM_WORDS, s) and re.search(TOTAL_WORDS, s):
        return "sum_total"

    # Intenção 4: Último gasto/lançamento
    if re.search(LAST_WORDS, s) and re.search(TX_WORDS, s):
        return "last_transaction"
    # Heurística para pegar "último gasto"
    if re.search(TX_WORDS, s) and not re.search(NUM_WORDS, s) and not re.search(LIST_WORDS, s):
        return "last_transaction"
    
    # Intenção 5: Soma por categoria (contém palavra de número + palavra de categoria)
    if re.search(NUM_WORDS, s) and re.search(CAT_WORDS, s):
        return "sum_by_category"

    # Intenção 6: Pediu um número, mas sem especificar categoria ou total
    if re.search(NUM_WORDS, s):
        return "need_category"

    # Intenção 7: Fallback para busca semântica (RAG)
    return "rag_text"


def period(q: str):
    """
    Extrai um período de tempo ([data_inicio, data_fim)) da pergunta.
    Usa uma hierarquia de ferramentas para encontrar a data.
    """
    s = (q or "").lower()
    today = date.today()

    # Prioridade 1: Tenta extrair um mês específico como "em julho"
    dfrom, dto = extract_period_from_month(q)
    if dfrom and dto:
        return dfrom, dto

    # Prioridade 2: Tenta extrair "últimos X dias/semanas/meses"
    match = re.search(r"(?:[uú]ltimos?|nos?)\s+(\d+)\s+(dias?|semanas?|m[eê]s|meses)", s)
    if match:
        valor = int(match.group(1))
        unidade = match.group(2)
        
        delta = timedelta(days=0)
        if "dia" in unidade:
            delta = timedelta(days=valor)
        elif "semana" in unidade:
            delta = timedelta(weeks=valor)
        elif "mês" in unidade or "mes" in unidade:
            delta = timedelta(days=valor * 30) # Aproximação

        dfrom = today - delta
        dto = today + timedelta(days=1)
        return dfrom, dto

    # Prioridade 3: Fallbacks para "semana passada" e "mês passado"
    if re.search(r"\bsemana\s+passad", s):
        this_week_monday = today - timedelta(days=today.weekday())
        last_week_monday = this_week_monday - timedelta(days=7)
        return last_week_monday, this_week_monday

    if re.search(r"\bm[eê]s\s+passad", s):
        first_this_month = today.replace(day=1)
        first_prev_month = (first_this_month - timedelta(days=1)).replace(day=1)
        return first_prev_month, first_this_month
    
    # Padrão final: Se nada for encontrado, retorna os últimos 30 dias.
    dfrom = today - timedelta(days=30)
    dto   = today + timedelta(days=1)
    return dfrom, dto


def category(q: str):
    """
    Extrai a primeira categoria mencionada na pergunta.
    """
    s = (q or "").lower()
    if "aliment" in s: return "alimentacao"
    if "lazer" in s: return "lazer"
    if "assin" in s: return "assinatura"
    if "transporte" in s: return "transporte"
    if "saud" in s: return "saude"
    if "educa" in s: return "educacao"
    return None