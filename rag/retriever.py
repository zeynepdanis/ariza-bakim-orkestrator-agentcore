"""Lokal RAG retriever.

Manuel + gecmis ariza kayitlarini (data/manuals/*.md) bolumlere ayirir, lokal
embedding (nomic-embed-text, llm_client uzerinden) ile vektorler ve benzerlik
aramasi yapar.

ChromaDB varsa onu kullanir (kalici indeks). Yoksa saf-numpy kosinus benzerligine
duser. Her iki yolda da embedding LOKAL Ollama'dan gelir — internet yok.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from llm_client import client as llm  # noqa: E402

try:
    import chromadb  # noqa: E402
    HAVE_CHROMA = True
except Exception:  # pragma: no cover
    HAVE_CHROMA = False


def _chunk_markdown(text: str, source: str) -> list[dict]:
    """Markdown'i `##` bashklarina gore parcalara ayirir."""
    chunks: list[dict] = []
    parts = re.split(r"(?m)^##\s+", text)
    for part in parts:
        part = part.strip()
        if not part or part.startswith("#"):
            # ilk (## oncesi) blok genelde baslik/aciklama; cok kisaysa atla
            if len(part) < 40:
                continue
        title = part.splitlines()[0] if part else ""
        chunks.append({"text": part, "source": source, "title": title})
    return [c for c in chunks if len(c["text"]) > 30]


def _load_chunks() -> list[dict]:
    chunks: list[dict] = []
    for md in sorted(config.MANUAL_DIR.glob("*.md")):
        chunks.extend(_chunk_markdown(md.read_text(encoding="utf-8"), md.name))
    return chunks


class Retriever:
    def __init__(self) -> None:
        self._chunks: list[dict] = []
        self._matrix: np.ndarray | None = None      # numpy fallback icin
        self._collection = None                       # chroma icin
        self._ready = False

    def build(self, force: bool = False) -> str:
        """Indeksi kurar. Donen: kullanilan backend adi."""
        self._chunks = _load_chunks()
        texts = [c["text"] for c in self._chunks]
        embeddings = llm.embed(texts)

        if HAVE_CHROMA:
            chroma_client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
            name = "manuals"
            if force:
                try:
                    chroma_client.delete_collection(name)
                except Exception:
                    pass
            try:
                col = chroma_client.get_collection(name)
                if col.count() == 0:
                    raise ValueError("empty")
            except Exception:
                col = chroma_client.create_collection(name, metadata={"hnsw:space": "cosine"})
                col.add(
                    ids=[f"c{i}" for i in range(len(texts))],
                    documents=texts,
                    embeddings=embeddings,
                    metadatas=[{"source": c["source"], "title": c["title"]} for c in self._chunks],
                )
            self._collection = col
            self._ready = True
            return "chromadb"

        # ---- numpy fallback ----
        mat = np.array(embeddings, dtype=float)
        mat /= (np.linalg.norm(mat, axis=1, keepdims=True) + 1e-9)
        self._matrix = mat
        self._ready = True
        return "numpy-cosine"

    def search(self, query: str, k: int = 3) -> list[dict]:
        if not self._ready:
            self.build()

        if self._collection is not None:
            res = self._collection.query(
                query_embeddings=llm.embed([query]),
                n_results=k,
            )
            out = []
            docs = res["documents"][0]
            metas = res["metadatas"][0]
            dists = res.get("distances", [[None] * len(docs)])[0]
            for doc, meta, dist in zip(docs, metas, dists):
                score = (1.0 - dist) if dist is not None else None
                out.append({"text": doc, "source": meta.get("source"),
                            "title": meta.get("title"), "score": score})
            return out

        # numpy fallback
        q = np.array(llm.embed([query])[0], dtype=float)
        q /= (np.linalg.norm(q) + 1e-9)
        sims = self._matrix @ q
        idx = np.argsort(sims)[::-1][:k]
        return [{
            "text": self._chunks[i]["text"],
            "source": self._chunks[i]["source"],
            "title": self._chunks[i]["title"],
            "score": float(sims[i]),
        } for i in idx]


# Paylasilan tekil retriever
retriever = Retriever()
