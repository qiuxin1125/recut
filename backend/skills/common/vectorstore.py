"""向量库：Chroma 可用则用 Chroma，否则用 JSON 持久化的纯 Python 余弦检索（ADR 0003）。"""
import json
import math
from pathlib import Path

from app import config

try:
    import chromadb
    _HAS_CHROMA = True
except ImportError:
    _HAS_CHROMA = False


class SimpleVectorStore:
    """每个 collection 一个 JSON 文件；千级向量暴力检索足够快。"""

    def __init__(self, name: str):
        self.path = Path(config.VECTOR_DIR) / f"{name}.json"
        self._items: list[dict] = []
        if self.path.exists():
            self._items = json.loads(self.path.read_text())

    def _save(self):
        self.path.write_text(json.dumps(self._items, ensure_ascii=False))

    def add(self, ids, embeddings, documents, metadatas):
        existing = {it["id"] for it in self._items}
        for i, e, d, m in zip(ids, embeddings, documents, metadatas):
            if i in existing:
                self._items = [it for it in self._items if it["id"] != i]
            self._items.append({"id": i, "emb": e, "doc": d, "meta": m})
        self._save()

    def query(self, embedding, top_k=5, where: dict | None = None):
        def ok(meta):
            return all(meta.get(k) == v for k, v in (where or {}).items())

        qn = math.sqrt(sum(v * v for v in embedding)) or 1.0
        scored = []
        for it in self._items:
            if not ok(it["meta"]):
                continue
            dot = sum(a * b for a, b in zip(embedding, it["emb"]))
            n = math.sqrt(sum(v * v for v in it["emb"])) or 1.0
            scored.append((dot / (qn * n), it))
        scored.sort(key=lambda x: -x[0])
        return [{"id": it["id"], "document": it["doc"], "metadata": it["meta"],
                 "score": round(s, 4)} for s, it in scored[:top_k]]

    def count(self):
        return len(self._items)

    def reset(self):
        self._items = []
        self.path.unlink(missing_ok=True)


class ChromaStore:
    def __init__(self, name: str):
        self._client = chromadb.PersistentClient(path=str(config.DATA_DIR / "chroma"))
        self._col = self._client.get_or_create_collection(name)
        self._name = name

    def add(self, ids, embeddings, documents, metadatas):
        self._col.upsert(ids=ids, embeddings=embeddings,
                         documents=documents, metadatas=metadatas)

    def query(self, embedding, top_k=5, where: dict | None = None):
        res = self._col.query(query_embeddings=[embedding], n_results=top_k,
                              where=where or None)
        out = []
        for i in range(len(res["ids"][0])):
            out.append({
                "id": res["ids"][0][i],
                "document": res["documents"][0][i],
                "metadata": res["metadatas"][0][i],
                "score": round(1 - res["distances"][0][i], 4),
            })
        return out

    def count(self):
        return self._col.count()

    def reset(self):
        self._client.delete_collection(self._name)
        self._col = self._client.get_or_create_collection(self._name)


def get_store(name: str):
    return ChromaStore(name) if _HAS_CHROMA else SimpleVectorStore(name)


def store_backend() -> str:
    return "chroma" if _HAS_CHROMA else "simple"
