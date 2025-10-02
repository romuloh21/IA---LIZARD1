# index_qdrant.py  (versão com mudanças mínimas)
import os
import psycopg
from dotenv import load_dotenv
from langchain_core.documents import Document
from langchain_community.embeddings import OllamaEmbeddings
from langchain_community.vectorstores import Qdrant
from qdrant_client import QdrantClient
from qdrant_client.models import VectorParams, Distance
from qdrant_client.http import models as qm  # <-- (novo) para filtros

load_dotenv()
QDRANT_HOST = os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
COLLECTION_NAME = "extrato_financeiro"
EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "mxbai-embed-large")
REINDEX_USER = os.getenv("REINDEX_USER")  # <-- (novo) UUID alvo

PG = dict(
    host=os.getenv("PGHOST", "localhost"),
    port=int(os.getenv("PGPORT", "5432")),
    user=os.getenv("PGUSER", "postgres"),
    password=os.getenv("PGPASSWORD"),
    dbname=os.getenv("PGDATABASE", "extrato_financeiro"),
)

def carregar_transacoes(usuario_ref: str | None = None):
    with psycopg.connect(**PG) as conn, conn.cursor() as cur:
        if usuario_ref:
            cur.execute("""
                SELECT id, descricao, categoria, data, valor, usuario_ref, usuario_id
                FROM public.transacoes
                WHERE usuario_ref = %s
                ORDER BY data DESC
            """, (usuario_ref,))
        else:
            cur.execute("""
                SELECT id, descricao, categoria, data, valor, usuario_ref, usuario_id
                FROM public.transacoes
                ORDER BY data DESC
            """)
        return cur.fetchall()

def gerar_documentos(rows):
    docs = []
    for id_, desc, cat, dt, val, uref, uid in rows:
        conteudo = f"{desc} {cat} R${float(val)}"
        docs.append(Document(
            page_content=conteudo,
            metadata={
                "id": str(id_),
                "data": str(dt),
                "valor": float(val),
                "usuario_ref": str(uref) if uref else None,
                "usuario_id": uid,
                "text": conteudo,  # opcional; útil no RAG
            }
        ))
    return docs

def delete_points_do_usuario(client: QdrantClient, usuario_ref: str):
    flt = qm.Filter(must=[qm.FieldCondition(
        key="usuario_ref", match=qm.MatchValue(value=usuario_ref)
    )])
    client.delete(collection_name=COLLECTION_NAME, points_selector=qm.FilterSelector(filter=flt))
    print(f"🧹 Removidos pontos antigos do usuário {usuario_ref}")

def main():
    # 1) Carregar transações (apenas do usuário se REINDEX_USER estiver definido)
    rows = carregar_transacoes(REINDEX_USER)
    print(f"Carregadas {len(rows)} transações" + (f" do usuário {REINDEX_USER}" if REINDEX_USER else ""))

    # 2) Embedder e dimensão dinâmica (evita '1024' fixo)
    embeddings = OllamaEmbeddings(model=EMBED_MODEL)
    dim = len(embeddings.embed_query("probe-dimension"))
    client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)

    # 3) Garantir coleção com a dimensão correta
    exists = any(c.name == COLLECTION_NAME for c in client.get_collections().collections)
    if not exists:
        client.recreate_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
        )
        print(f"✅ Coleção '{COLLECTION_NAME}' criada (dim={dim}, cosine)")
    else:
        try:
            info = client.get_collection(COLLECTION_NAME)
            cur_dim = info.config.params.vectors.size
            if cur_dim != dim:
                raise RuntimeError(f"Dimensão da coleção ({cur_dim}) ≠ embedder ({dim}). Recrie a coleção.")
        except Exception:
            pass  # mantém comportamento original se não houver suporte ao campo

    # 4) Se foi pedido reindex de um usuário específico, apague os pontos dele antes
    if REINDEX_USER:
        delete_points_do_usuario(client, REINDEX_USER)

    # 5) Inserir documentos
    vs = Qdrant(client=client, collection_name=COLLECTION_NAME, embeddings=embeddings)
    if rows:
        vs.add_documents(gerar_documentos(rows))
    print("✅ Vetorização concluída" + (f" (apenas {REINDEX_USER})" if REINDEX_USER else ""))
    
if __name__ == "__main__":
    main()
