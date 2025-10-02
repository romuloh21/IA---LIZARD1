# core/planner_light.py
import re
from datetime import date, timedelta

NUM_WORDS   = r"(quanto|total|soma|gastei|gastos|m[eé]dia)"
CAT_WORDS   = r"(aliment|mercad|lazer|assin|transporte|sa[uú]de|educa[cç][aã]o)"
LIST_WORDS  = r"(listar|lista|mostra|mostrar)"
LAST_WORDS  = r"(últim|ultimo|mais\s+recente|recente)"
TX_WORDS    = r"(gasto|despesa|lan[cç]amento|compra|transa[cç][aã]o)"

def intent(q: str) -> str:
    s = (q or "").lower().strip()

    # 1) Último gasto/lançamento — cobre "ultimo/último", "recente", etc.
    if re.search(LAST_WORDS, s) and re.search(TX_WORDS, s):
        return "last_transaction"
    # Heurística: se falar em "gasto/despesa" sem pedir soma/total → último
    if re.search(TX_WORDS, s) and not re.search(NUM_WORDS, s) and not re.search(LIST_WORDS, s):
        return "last_transaction"

    # 2) Listar transações
    if re.search(LIST_WORDS, s) and re.search(TX_WORDS, s):
        return "list_transactions"

    # 3) Soma por categoria (quanto/total + categoria)
    if re.search(NUM_WORDS, s) and re.search(CAT_WORDS, s):
        return "sum_by_category"

    # 4) Pediu número mas não disse categoria
    if re.search(NUM_WORDS, s):
        return "need_category"

    # 5) Caso geral: RAG textual
    return "rag_text"


# As funções abaixo podem ser as que você já tinha; deixo cascas seguras:
def period(q: str):
    """Exemplo simples: últimos 30 dias por padrão."""
    today = date.today()
    dfrom = today - timedelta(days=30)
    dto   = today + timedelta(days=1)  # exclusivo
    return dfrom, dto

def category(q: str):
    s = (q or "").lower()
    # mapeamento simples; ajuste para o seu conjunto real
    if "aliment" in s: return "alimentacao"
    if "lazer" in s: return "lazer"
    if "assin" in s: return "assinatura"
    if "transporte" in s: return "transporte"
    if "saud" in s: return "saude"
    if "educa" in s: return "educacao"
    return None


# Em planner_light.py
META_WORDS = r"(quem é você|sua fun[cç][aã]o|o que (voce|vc) faz|ajuda|help)"

def intent(q: str) -> str:
    s = q.lower().strip()
    if re.search(META_WORDS, s):
        return "meta_question"
    # ... resto das regras