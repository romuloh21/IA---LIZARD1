# tools/date_tool.py
import re
from datetime import date, timedelta

# Dicionário para traduzir nomes de meses para números
MONTHS = {
    "janeiro": 1, "fevereiro": 2, "março": 3, "marco": 3,
    "abril": 4, "maio": 5, "junho": 6, "julho": 7,
    "agosto": 8, "setembro": 9, "outubro": 10,
    "novembro": 11, "dezembro": 12
}

def extract_period_from_month(q: str):
    """
    Verifica se a pergunta especifica um mês (ex: "em julho", "de agosto")
    e retorna o intervalo de datas correspondente a esse mês no ano corrente.
    """
    s = (q or "").lower()
    
    # Regex para encontrar "em/de/no mês de" seguido de um nome de mês
    month_regex = r"\b(" + "|".join(MONTHS.keys()) + r")\b"
    match = re.search(month_regex, s)

    if not match:
        return None, None # Se não encontrar um mês, não faz nada

    month_name = match.group(1)
    month_number = MONTHS[month_name]
    
    today = date.today()
    # Lógica simples: Assume o ano corrente.
    # (Poderia ser melhorado para saber se "janeiro" se refere a este ano ou ao próximo)
    year = today.year
    
    # Data de início é o primeiro dia do mês encontrado
    dfrom = date(year, month_number, 1)
    
    # Data de fim (exclusiva) é o primeiro dia do mês seguinte
    if month_number == 12:
        dto = date(year + 1, 1, 1)
    else:
        dto = date(year, month_number + 1, 1)
        
    print(f"Date tool encontrou período: {dfrom} a {dto}")
    return dfrom, dto 

# tools/date_tool.py
# (O código anterior, como MONTHS e extract_period_from_month, continua no arquivo)

def _find_period_in_substring(text: str):
    """
    Função auxiliar que procura por um período em um pedaço de texto.
    Simplificação da nossa 'period' principal para ser usada aqui.
    """
    # Tenta extrair um mês específico primeiro (ex: "gastos de julho")
    dfrom, dto = extract_period_from_month(text)
    if dfrom:
        return dfrom, dto

    # Tenta extrair "mês passado"
    if "mês passado" in text:
        today = date.today()
        first_this_month = today.replace(day=1)
        dfrom = (first_this_month - timedelta(days=1)).replace(day=1)
        dto = first_this_month
        return dfrom, dto

    # Tenta extrair "mês atual" ou "este mês"
    if "mês atual" in text or "este mês" in text:
        today = date.today()
        dfrom = today.replace(day=1)
        # Lógica para achar o próximo mês
        if dfrom.month == 12:
            dto = dfrom.replace(year=dfrom.year + 1, month=1)
        else:
            dto = dfrom.replace(month=dfrom.month + 1)
        return dfrom, dto

    return None, None # Não encontrou nada


def extract_comparison_periods(q: str):
    """
    Tenta extrair DOIS períodos de uma pergunta de comparação.
    Ex: "compare gastos de julho COM agosto"
    Retorna ((dfrom1, dto1), (dfrom2, dto2))
    """
    s = (q or "").lower()
    
    # Tenta quebrar a frase em duas partes usando palavras de comparação
    parts = re.split(r"\s+(?:com|vs|contra)\s+", s)
    
    if len(parts) != 2:
        return None, None # Não é uma comparação simples de duas partes

    part1, part2 = parts
    
    period1_from, period1_to = _find_period_in_substring(part1)
    period2_from, period2_to = _find_period_in_substring(part2)

    if period1_from and period2_from:
        return (period1_from, period1_to), (period2_from, period2_to)
    
    return None, None