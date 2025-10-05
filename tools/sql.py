import os
import psycopg
from decimal import Decimal
from dotenv import load_dotenv

load_dotenv()
PG = dict(
    host=os.getenv("PGHOST", "localhost"),
    port=int(os.getenv("PGPORT", "5432")),
    user=os.getenv("PGUSER", "postgres"),
    password=os.getenv("PGPASSWORD"),
    dbname=os.getenv("PGDATABASE", "extrato_financeiro"),
)

USE_UNACCENT = os.getenv("PG_UNACCENT", "0") == "1"  # opcional

def _to_float(x):
    if isinstance(x, Decimal):
        return float(x)
    return float(x or 0)

def _row_to_dict(cols, row):
    d = dict(zip(cols, row))
    # normalizações mínimas
    if "valor" in d:
        d["valor"] = _to_float(d["valor"])
    if "data" in d and hasattr(d["data"], "isoformat"):
        d["data"] = d["data"].isoformat()
    if "criado_em" in d and d["criado_em"] is not None and hasattr(d["criado_em"], "isoformat"):
        d["criado_em"] = d["criado_em"].isoformat()
    return d

def sum_by_category(user_id: str, category: str, dfrom, dto) -> float:
    """
    Soma dos valores no período [dfrom, dto) para uma categoria.
    Não inverte sinal: assume 'valor' já negativo p/ despesa e positivo p/ receita.
    """
    if USE_UNACCENT:
        sql = """
          SELECT COALESCE(SUM(valor), 0) AS total
          FROM public.transacoes
          WHERE usuario_ref = %s
            AND unaccent(lower(categoria)) = unaccent(lower(%s))
            AND data >= %s AND data < %s
        """
    else:
        sql = """
          SELECT COALESCE(SUM(valor), 0) AS total
          FROM public.transacoes
          WHERE usuario_ref = %s
            AND lower(categoria) = lower(%s)
            AND data >= %s AND data < %s
        """
    with psycopg.connect(**PG) as conn, conn.cursor() as cur:
        cur.execute(sql, (user_id, category, dfrom, dto))
        row = cur.fetchone()
        return _to_float(row[0] if row else 0)

def list_transactions(user_id: str, dfrom, dto, limit: int = 100):
    """
    Lista transações do período [dfrom, dto), mais recentes primeiro.
    """
    sql = """
      SELECT id, descricao, valor, categoria, data, tipo, criado_em
      FROM public.transacoes
      WHERE usuario_ref = %s
        AND data >= %s AND data < %s
      ORDER BY data DESC, criado_em DESC NULLS LAST
      LIMIT %s
    """
    with psycopg.connect(**PG) as conn, conn.cursor() as cur:
        cur.execute(sql, (user_id, dfrom, dto, limit))
        cols = [c.name for c in cur.description]
        return [_row_to_dict(cols, r) for r in cur.fetchall()]

def last_transaction(user_id: str):
    """
    Último lançamento do usuário (ordena por data e, em empate, por criado_em).
    """
    sql = """
      SELECT id, data, descricao, categoria, valor, tipo, criado_em
      FROM public.transacoes
      WHERE usuario_ref = %s
      ORDER BY data DESC, criado_em DESC NULLS LAST
      LIMIT 1
    """
    with psycopg.connect(**PG) as conn, conn.cursor() as cur:
        cur.execute(sql, (user_id,))
        row = cur.fetchone()
        if not row:
            return None
        cols = [c.name for c in cur.description]
        return _row_to_dict(cols, row)

def sum_total(user_id: str, dfrom, dto) -> float:
    sql = """
      SELECT COALESCE(SUM(valor), 0) AS total
      FROM public.transacoes
      WHERE usuario_ref = %s
        AND data >= %s AND data < %s
    """
    with psycopg.connect(**PG) as conn, conn.cursor() as cur:
        cur.execute(sql, (user_id, dfrom, dto))
        row = cur.fetchone()
        return _to_float(row[0] if row else 0)

# Em tools/sql.py
def get_top_categories(user_id: str, dfrom, dto, limit: int = 5):
    sql = """
        SELECT categoria, COALESCE(SUM(valor), 0) as total
        FROM public.transacoes
        WHERE usuario_ref = %s
          AND data >= %s AND data < %s
          AND valor < 0 -- Opcional: focar apenas em despesas
        GROUP BY categoria
        ORDER BY total ASC -- ASC pois despesas são negativas
        LIMIT %s
    """
    with psycopg.connect(**PG) as conn, conn.cursor() as cur:
        cur.execute(sql, (user_id, dfrom, dto, limit))
        cols = [c.name for c in cur.description]
        return [_row_to_dict(cols, r) for r in cur.fetchall()]
    