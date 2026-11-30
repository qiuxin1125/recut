"""文本向量化：豆包 Embedding 优先，降级为字符 n-gram 哈希向量（确定性、离线可用）。"""
import hashlib
import math

from app import config


def _hash_embed(text: str, dim: int = config.EMBED_DIM) -> list[float]:
    """中文友好的字符 1/2-gram 哈希 Embedding，L2 归一化。"""
    vec = [0.0] * dim
    chars = [c for c in text if not c.isspace()]
    grams = chars + ["".join(p) for p in zip(chars, chars[1:])]
    for g in grams:
        h = int.from_bytes(hashlib.md5(g.encode()).digest()[:8], "big")
        idx = h % dim
        sign = 1.0 if (h >> 63) & 1 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class Embedder:
    def __init__(self):
        self.provider = "doubao" if config.ARK_API_KEY else "hash"

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self.provider == "doubao":
            try:
                return self._doubao(texts)
            except Exception:
                self.provider = "hash"  # 出错后整库统一降级，避免混用两种空间
        return [_hash_embed(t) for t in texts]

    def embed_one(self, text: str) -> list[float]:
        return self.embed([text])[0]

    def _doubao(self, texts: list[str]) -> list[list[float]]:
        import httpx
        resp = httpx.post(
            f"{config.ARK_BASE_URL}/embeddings",
            headers={"Authorization": f"Bearer {config.ARK_API_KEY}"},
            json={"model": config.ARK_EMBED_MODEL, "input": texts},
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()["data"]
        return [d["embedding"] for d in sorted(data, key=lambda d: d["index"])]


_embedder: Embedder | None = None


def get_embedder() -> Embedder:
    global _embedder
    if _embedder is None:
        _embedder = Embedder()
    return _embedder
