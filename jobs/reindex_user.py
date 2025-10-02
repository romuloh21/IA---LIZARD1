import os, psycopg
from pathlib import Path
from dotenv import load_dotenv
from qdrant_client import QdrantClient
from qdrant_client.models import Filter, FieldCondition, MatchValue, VectorParams, Distance
from langchain_core.documents import Document
from langchain_ollama import OllamaEmbeddings
from langchain_qdrant import QdrantVectorStore

load_dotenv(dotenv_path=Path(__file__).resolve().parents[1] / ".env")

QDRANT_HOST = os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
COL = "extrato_financeiro"
EMBED = os.getenv("OLLAMA_EMBED_MODEL", "mxbai-embed-large")

PG = dict(
    host=os.getenv("PGHOST","localhost"),
    port=int(os.getenv("PGPORT","5432")),
    user=os.getenv("PGUSER","postgres"),
    password=os.getenv("PGPASSWORD"),
    dbname=os.getenv("PGDATABASE","extrato_financeiro"),
)

USER = os.getenv("REINDEX_USER")  # passe REINDEX_USER=<uuid> no ambiente

def carregar(u):
    with psycopg.connect(**PG) as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT id, descricao, categoria, data, valor
            FROM public.transacoes
            WHERE usuario_ref = %s
            ORDER BY data DESC, criado_em DESC NULLS LAST
        """, (u,))
        rows = cur.fetchall()
    docs = []
    for id_, desc, cat, dt, val in rows:
        docs.append(Document(
            page_content=f"{desc} {cat} R${float(val)}",
            metadata={
                "id": str(id_), "data": str(dt), "valor": float(val),
                "usuario_ref": USER
            }
        ))
    return docs

def main():
    if not USER:
        raise SystemExit("Defina REINDEX_USER=<uuid>")

    client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT, check_compatibility=False)

    # garante coleção
    exists = any(c.name == COL for c in client.get_collections().collections)
    if not exists:
        client.recreate_collection(COL, vectors_config=VectorParams(size=1024, distance=Distance.COSINE))

    # apaga vetores anteriores desse usuário
    client.delete(
        collection_name=COL,
        points_selector=Filter(must=[FieldCondition(key="usuario_ref", match=MatchValue(value=USER))])
    )

    # reindexa
    embeddings = OllamaEmbeddings(model=EMBED)
    vs = QdrantVectorStore(client=client, collection_name=COL, embedding=embeddings)
    docs = carregar(USER)
    if docs:
        vs.add_documents(docs)
    print(f"✅ Reindexado: {len(docs)} docs para usuario_ref={USER}")

if __name__ == "__main__":
    main()
