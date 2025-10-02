# rag.py (revisado, mudanças mínimas)
import os
from functools import lru_cache
from dotenv import load_dotenv

from qdrant_client import QdrantClient
from qdrant_client.http import models as qm  # <- usa o namespace http.models

from langchain_community.vectorstores import Qdrant as QdrantVS
from langchain_community.embeddings import OllamaEmbeddings

load_dotenv()

QDRANT_HOST = os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
COLLECTION_NAME = "extrato_financeiro"
EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "mxbai-embed-large")

# threshold padrão (cosine). Ajuste via env se quiser.
SCORE_THRESHOLD = float(os.getenv("RAG_SCORE_THRESHOLD", "0.70"))

# compat (opcional) para dados antigos com "usuario_id"
ALLOW_LEGACY_USER_ID = os.getenv("RAG_ALLOW_USERID_COMPAT", "0") == "1"


@lru_cache(maxsize=1)
def _client() -> QdrantClient:
    return QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)

@lru_cache(maxsize=1)
def _emb() -> OllamaEmbeddings:
    return OllamaEmbeddings(model=EMBED_MODEL)


def _user_filter(user_id: str) -> qm.Filter:
    if not user_id:
        # Projeto define filtro obrigatório por usuário para evitar vazamento de dados
        raise ValueError("user_id obrigatório para o RAG (filtro por usuario_ref).")
    if ALLOW_LEGACY_USER_ID:
        # OR: usuario_ref == user_id  OU  usuario_id == user_id
        return qm.Filter(should=[
            qm.FieldCondition(key="usuario_ref", match=qm.MatchValue(value=user_id)),
            qm.FieldCondition(key="usuario_id", match=qm.MatchValue(value=user_id)),
        ])
    # padrão: filtro estrito por usuario_ref
    return qm.Filter(must=[
        qm.FieldCondition(key="usuario_ref", match=qm.MatchValue(value=user_id))
    ])


def get_retriever(k: int = 5, user_id: str | None = None, threshold: float | None = SCORE_THRESHOLD):
    """
    Cria um retriever LangChain(Qdrant) com:
      - filtro obrigatório por usuário (usuario_ref)
      - threshold de score (cosine) para evitar passar contexto fraco
    """
    if user_id is None or not str(user_id).strip():
        raise ValueError("Informe user_id para o retriever (evita vazamento entre usuários).")

    vs = QdrantVS(
        client=_client(),
        collection_name=COLLECTION_NAME,
        embeddings=_emb(),
    )

    # search_type com threshold quando definido
    if threshold is not None:
        search_type = "similarity_score_threshold"
        search_kwargs = {"k": k, "score_threshold": float(threshold), "filter": _user_filter(user_id)}
    else:
        search_type = "similarity"
        search_kwargs = {"k": k, "filter": _user_filter(user_id)}

    return vs.as_retriever(search_type=search_type, search_kwargs=search_kwargs)
