"""Skill: shot-search — 卡点描述 → 向量检索 → TopN 候选镜头。

用法（CLI）:
    python -m skills.shot_search --show-id 1 --query "主角第一次愤怒的特写" [--top-k 5]
"""
import argparse
import json
import re

from app import config, db
from .common.embeddings import get_embedder
from .common.vectorstore import get_store


def _terms(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", text.casefold())
    return {term for word in words for term in (
        [word[i:i + 2] for i in range(len(word) - 1)]
        if len(word) > 1 and "\u4e00" <= word[0] <= "\u9fff" else [word]
    )}


def run(show_id: int, query: str, top_k: int = 5,
        exclude_shot_ids: list[int] | None = None) -> list[dict]:
    db.init_db()
    exclude = set(exclude_shot_ids or [])
    terms = _terms(query)
    if not terms or top_k < 1:
        return []
    shots = {row["id"]: row for row in db.query(
        """SELECT s.*, e.episode_no FROM shot s JOIN episode e ON s.episode_id=e.id
           WHERE e.show_id=? AND TRIM(COALESCE(s.description,'')) != ''
             AND s.description NOT LIKE '%离线占位描述%'""", (show_id,)
    ) if row["id"] not in exclude}
    ranked = {}
    for sid, shot in shots.items():
        overlap = terms & _terms(shot["description"])
        if overlap:
            ranked[sid] = (1 + len(overlap) / len(terms), "描述命中")

    if config.ARK_API_KEY and shots and len(ranked) < top_k:
        store = get_store(f"show_{show_id}")
        embedder = get_embedder()
        emb = embedder.embed_one(query)
        if embedder.provider == "doubao" and store.count():
            for hit in store.query(emb, top_k=min(store.count(), top_k + len(exclude) + len(ranked)),
                                   where={"show_id": show_id}):
                sid = hit["metadata"]["shot_id"]
                shot = shots.get(sid)
                if (shot and sid not in ranked and hit["score"] > 0
                        and hit["document"].startswith(shot["description"] + " 情绪:")):
                    ranked[sid] = (hit["score"], "语义候选")

    out = []
    for sid, (score, reason) in sorted(ranked.items(), key=lambda item: (-item[1][0], item[0]))[:top_k]:
        shot = shots[sid]
        out.append({
            "shot_id": shot["id"],
            "episode_id": shot["episode_id"],
            "episode_no": shot["episode_no"],
            "start": shot["start_sec"],
            "end": shot["end_sec"],
            "description": shot["description"],
            "emotion": shot["emotion"],
            "scene": shot["scene"],
            "action": shot["action"],
            "thumb_path": shot["thumb_path"],
            "score": min(score, 1.0),
            "reason": reason,
        })
    return out


def main():
    ap = argparse.ArgumentParser(description="卡点描述 → TopN 候选镜头")
    ap.add_argument("--show-id", type=int, required=True)
    ap.add_argument("--query", required=True)
    ap.add_argument("--top-k", type=int, default=5)
    args = ap.parse_args()
    print(json.dumps(run(args.show_id, args.query, args.top_k),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
