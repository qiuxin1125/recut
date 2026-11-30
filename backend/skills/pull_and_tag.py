"""Skill: pull-and-tag — 视频 → 镜头切分 + 多模态打标 + 向量入库。

用法（CLI）:
    python -m skills.pull_and_tag --video path.mp4 [--episode-id 1] [--show-id 1] [--out shots.json]

输出: 结构化镜头列表 JSON；若给了 episode-id 则同时写 DB 与向量库。
"""
import argparse
import json
import sys
from pathlib import Path

from app import config, db
from .common import ffmpeg_utils as ff
from .common.embeddings import get_embedder
from .common.vectorstore import get_store
from .common.vision import get_tagger


def split_shots(video: str) -> list[dict]:
    """FFmpeg 转场检测切分镜头；过短合并、过长拆分（PRD 决策1 的工程化变体）。"""
    total = ff.duration_of(video)
    cuts = ff.detect_scene_changes(video, config.SCENE_THRESHOLD)
    if not any(0 < t < total for t in cuts):
        interval = min(5.0, config.MAX_SHOT_SEC)
        cuts = [interval * i for i in range(1, int(total / interval) + 1)]

    shots, start = [], 0.0
    for end in (t for t in cuts if 0 < t < total):
        if end - start < config.MIN_SHOT_SEC:
            continue
        shots.append({"start": round(start, 3), "end": round(end, 3)})
        start = end
    if total > start:
        if shots and total - start < 0.5:
            shots[-1]["end"] = round(total, 3)
        else:
            shots.append({"start": round(start, 3), "end": round(total, 3)})
    # 过长镜头拆分
    final = []
    for s in shots:
        t = s["start"]
        while s["end"] - t > config.MAX_SHOT_SEC:
            final.append({"start": round(t, 3), "end": round(t + config.MAX_SHOT_SEC, 3)})
            t += config.MAX_SHOT_SEC
        final.append({"start": round(t, 3), "end": s["end"]})
    return [s for s in final if s["end"] - s["start"] >= 0.5]


def run(video: str, episode_id: int | None = None, show_id: int | None = None,
        progress=None) -> list[dict]:
    """返回镜头列表；episode_id 提供时写 DB + 向量库。progress: fn(0..1, msg)。"""
    def report(p, msg):
        if progress:
            progress(p, msg)

    video = str(Path(video).resolve())
    report(0.05, "检测转场")
    shots = split_shots(video)
    tagger = get_tagger()
    embedder = get_embedder()

    frames_dir = config.MEDIA_DIR / "frames" / f"ep{episode_id or 'adhoc'}"
    results = []
    for i, s in enumerate(shots):
        mid = (s["start"] + s["end"]) / 2
        thumb = str(frames_dir / f"shot_{i:04d}.jpg")
        ff.extract_frame(video, mid, thumb)
        tag = tagger.tag_frame(thumb, i, s["start"], s["end"])
        results.append({**s, **tag, "thumb_path": thumb})
        report(0.05 + 0.8 * (i + 1) / len(shots), f"打标 {i + 1}/{len(shots)}")

    if episode_id is not None:
        db.init_db()
        report(0.9, "写入数据库与向量库")
        ep = db.query_one("SELECT * FROM episode WHERE id=?", (episode_id,))
        sid = show_id or (ep["show_id"] if ep else 0)
        store = get_store(f"show_{sid}")
        db.execute("DELETE FROM shot WHERE episode_id=?", (episode_id,))
        ids, docs, metas = [], [], []
        for r in results:
            shot_id = db.execute(
                "INSERT INTO shot(episode_id,start_sec,end_sec,description,"
                "emotion,scene,action,embedding_id,thumb_path) VALUES(?,?,?,?,?,?,?,?,?)",
                (episode_id, r["start"], r["end"], r["description"], r["emotion"],
                 r["scene"], r["action"], f"shot_{episode_id}_{len(ids)}",
                 r["thumb_path"]))
            r["shot_id"] = shot_id
            if not r["description"]:
                continue
            ids.append(f"shot_{shot_id}")
            # 标签拼进文档提升字面召回
            docs.append(f"{r['description']} 情绪:{r['emotion']} 动作:{r['action']} 场景:{r['scene']}")
            metas.append({"shot_id": shot_id, "episode_id": episode_id,
                          "show_id": sid, "start": r["start"], "end": r["end"],
                          "emotion": r["emotion"], "scene": r["scene"],
                          "action": r["action"]})
        if ids:
            store.add(ids, embedder.embed(docs), docs, metas)
        db.execute("UPDATE episode SET tag_status='done', duration_sec=? WHERE id=?",
                   (int(ff.duration_of(video)), episode_id))
    report(1.0, "完成")
    return results


def main():
    ap = argparse.ArgumentParser(description="视频镜头切分 + 打标 + 向量入库")
    ap.add_argument("--video", required=True)
    ap.add_argument("--episode-id", type=int)
    ap.add_argument("--show-id", type=int)
    ap.add_argument("--out", help="输出 JSON 文件路径（默认打印到 stdout）")
    args = ap.parse_args()

    results = run(args.video, args.episode_id, args.show_id,
                  progress=lambda p, m: print(f"[{p * 100:5.1f}%] {m}", file=sys.stderr))
    payload = json.dumps(results, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload)
        print(f"已写入 {args.out}（{len(results)} 个镜头）", file=sys.stderr)
    else:
        print(payload)


if __name__ == "__main__":
    main()
