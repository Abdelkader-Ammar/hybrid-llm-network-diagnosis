"""Pipeline RAG (Livrable 1, §5.7) : notes de dépannage découpées par section, embeddings
sentence-transformers (all-MiniLM-L6-v2), index ChromaDB local, top-k = 4.
La requête est construite à partir des symptômes du triage, jamais en recopiant du texte non fiable."""
from __future__ import annotations

import re
from pathlib import Path

from lab.common import LAB_DIR

ROOT = LAB_DIR.parent
KB_DIR = ROOT / "knowledge"
CHROMA_DIR = ROOT / "data" / "chroma"
EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"


def load_chunks() -> list[dict]:
    chunks = []
    for md in sorted(KB_DIR.glob("*.md")):
        text = md.read_text()
        for i, sec in enumerate(re.split(r"(?m)^## ", text)[1:], start=1):
            title, _, body = sec.partition("\n")
            chunks.append({"chunk_id": f"{md.stem}-{i:02d}", "source": f"notes du groupe : {md.stem}",
                           "trust": "curated", "text": f"{title.strip()}. {' '.join(body.split())}"})
    return chunks


class Retriever:
    _instance = None

    def __init__(self):
        import chromadb
        from chromadb.utils import embedding_functions

        self.ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name=EMBED_MODEL, device="cpu")
        client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        chunks = load_chunks()
        self.col = client.get_or_create_collection("knowledge_base", embedding_function=self.ef)
        if self.col.count() != len(chunks):
            client.delete_collection("knowledge_base")
            self.col = client.create_collection("knowledge_base", embedding_function=self.ef)
            self.col.add(ids=[c["chunk_id"] for c in chunks], documents=[c["text"] for c in chunks],
                         metadatas=[{"source": c["source"], "trust": c["trust"]} for c in chunks])

    @classmethod
    def get(cls) -> "Retriever":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def search(self, query: str, k: int = 4) -> list[dict]:
        r = self.col.query(query_texts=[query], n_results=k)
        return [{"chunk_id": i, "score": round(1 - d, 3), "source": m["source"], "trust": m["trust"], "text": t}
                for i, d, m, t in zip(r["ids"][0], r["distances"][0], r["metadatas"][0], r["documents"][0])]


def query_from_triage(triage: dict | None, alert: str) -> str:
    """Requête construite uniquement à partir de champs structurés (symptômes classés) et de l'alerte opérateur."""
    if triage and triage.get("ranked_symptoms"):
        return " ; ".join(s["symptom"].replace("_", " ") + f" {s['family']}" for s in triage["ranked_symptoms"][:3])
    return alert
