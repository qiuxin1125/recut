"""Skill: video-assemble — 镜头列表 + 配音 + 字幕 → FFmpeg 渲染 MP4。

每个脚本段：按旁白时长分配已选镜头 → 拼接 → 必要时延长末帧；
所有段落视频 concat + 音频 concat → mux；同时产出 SRT 字幕与工程 JSON。

用法（CLI）:
    python -m skills.video_assemble --project-id 1 --mode preview   # 720p 快速代理
    python -m skills.video_assemble --project-id 1 --mode export    # 1080p 导出
    python -m skills.video_assemble --plan plan.json --out out.mp4  # 不依赖 DB 的纯管线模式
"""
import argparse
import json
import math
import shutil
import tempfile
import textwrap
import time
from pathlib import Path

from app import config, db
from .common import ffmpeg_utils as ff

MODES = {
    "preview": {"w": 1280, "h": 720, "crf": 28, "preset": "veryfast"},
    "export":  {"w": 1920, "h": 1080, "crf": 20, "preset": "medium"},
}

FPS = 25


def shot_windows(shots: list[dict], audio_sec: float) -> list[dict]:
    """短旁白优先保留每个已选镜头，再按可用画面分配剩余时间。"""
    budget = math.ceil(audio_sec * FPS)
    if len(shots) > budget:
        raise ValueError("选中的镜头多于这段音频能容纳的画格，请减少镜头或延长旁白。")
    durations = [max(1, math.floor((s["end"] - s["start"]) * FPS + 1e-6)) for s in shots]
    allocated = [0] * len(shots)
    for pos, i in enumerate(sorted(range(len(shots)), key=durations.__getitem__)):
        length = min(durations[i], budget // (len(shots) - pos))
        allocated[i] = length
        budget -= length
    return [{**s, "end": min(s["end"], s["start"] + length / FPS)}
            for s, length in zip(shots, allocated)]


def subtitle_cues(text: str, start: float, duration: float, first_number: int) -> list[str]:
    lines = textwrap.wrap(" ".join(text.split()), width=24)
    units = ["\n".join(lines[i:i + 2]) for i in range(0, len(lines), 2)]
    total = sum(len(unit) for unit in units)
    cues, elapsed = [], 0
    for number, unit in enumerate(units, start=first_number):
        left = start + duration * elapsed / total
        elapsed += len(unit)
        right = start + duration * elapsed / total
        cues.append(f"{number}\n{ff.fmt_srt_time(left)} --> {ff.fmt_srt_time(right)}\n{unit}")
    return cues


def assemble(plan: list[dict], out_path: str, mode: str = "preview",
             progress=None) -> dict:
    """plan: [{shots:[{video_path,start,end}], audio_path, text}] → MP4 + SRT。"""
    def report(p, msg):
        if progress:
            progress(p, msg)

    cfg = MODES[mode]
    workdir = Path(tempfile.mkdtemp(prefix="recut_"))
    seg_videos, srt_lines, cursor = [], [], 0.0
    try:
        for i, seg in enumerate(plan):
            audio_dur = ff.duration_of(seg["audio_path"])
            clips = []
            for j, shot in enumerate(shot_windows(seg["shots"], audio_dur)):
                clip = str(workdir / f"s{i}_c{j}.mp4")
                ff.cut_clip(shot["video_path"], shot["start"], shot["end"], clip,
                            cfg["w"], cfg["h"], cfg["crf"], fps=FPS)
                clips.append(clip)
            if not clips:  # 该段没选镜头：黑场兜底
                black = str(workdir / f"s{i}_black.mp4")
                ff.run([ff.FFMPEG, "-y", "-f", "lavfi",
                        "-i", f"color=c=black:s={cfg['w']}x{cfg['h']}:r={FPS}",
                        "-t", f"{audio_dur:.3f}", "-pix_fmt", "yuv420p", black])
                clips = [black]
            joined = str(workdir / f"s{i}_joined.mp4")
            ff.concat_videos(clips, joined) if len(clips) > 1 else shutil.copy(clips[0], joined)
            fitted = str(workdir / f"s{i}_fitted.mp4")
            ff.pad_video_to(joined, audio_dur, fitted)
            seg_videos.append(fitted)

            srt_lines.extend(subtitle_cues(seg["text"], cursor, audio_dur, len(srt_lines) + 1))
            cursor += audio_dur
            report(0.1 + 0.7 * (i + 1) / len(plan), f"合成段落 {i + 1}/{len(plan)}")

        report(0.85, "拼接与混流")
        full_video = str(workdir / "video.mp4")
        ff.concat_videos(seg_videos, full_video) if len(seg_videos) > 1 \
            else shutil.copy(seg_videos[0], full_video)
        full_audio = str(workdir / "audio.m4a")
        ff.concat_audios([s["audio_path"] for s in plan], full_audio)

        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        ff.mux(full_video, full_audio, out_path)
        srt_path = str(Path(out_path).with_suffix(".srt"))
        Path(srt_path).write_text("\n\n".join(srt_lines) + ("\n" if srt_lines else ""), encoding="utf-8")
        report(1.0, "完成")
        return {"output": out_path, "srt": srt_path,
                "duration": ff.duration_of(out_path),
                "resolution": f"{cfg['w']}x{cfg['h']}"}
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def build_plan_from_project(project_id: int) -> list[dict]:
    """从 DB 读项目脚本段，组装渲染 plan（要求各段已有配音与选中镜头）。"""
    db.init_db()
    segs = db.query("SELECT * FROM script_seg WHERE project_id=? ORDER BY seq",
                    (project_id,))
    if not segs:
        raise ValueError(f"项目 {project_id} 没有脚本段，请先生成脚本")
    plan = []
    for seg in segs:
        if not seg["audio_path"]:
            raise ValueError(f"脚本段 {seg['seq'] + 1} 还没有配音，请先生成配音")
        shots = []
        for sid in db.jloads(seg["picked_shot_ids"]):
            shot = db.query_one(
                """SELECT s.start_sec, s.end_sec, ep.video_path
                   FROM shot s JOIN episode ep ON ep.id=s.episode_id
                   JOIN project p ON p.show_id=ep.show_id
                   WHERE s.id=? AND p.id=?""", (sid, project_id))
            if not shot or not shot["video_path"] or not Path(shot["video_path"]).is_file():
                raise ValueError(f"脚本段 {seg['seq'] + 1} 的已选镜头 #{sid} 已不可用，请取消选择并重新选片")
            shots.append({"video_path": shot["video_path"],
                          "start": shot["start_sec"], "end": shot["end_sec"]})
        plan.append({"shots": shots, "audio_path": seg["audio_path"],
                     "text": seg["text"]})
    return plan


def render_project(project_id: int, mode: str = "preview", progress=None) -> dict:
    plan = build_plan_from_project(project_id)
    out = str(config.MEDIA_DIR / "renders" /
              f"p{project_id}_{mode}_{int(time.time())}.mp4")
    result = assemble(plan, out, mode, progress)
    db.execute(
        "INSERT INTO export(project_id,output_path,srt_path,kind,resolution,duration_sec)"
        " VALUES(?,?,?,?,?,?)",
        (project_id, result["output"], result["srt"], mode,
         result["resolution"], result["duration"]))
    # 工程文件（JSON 可重导入，PRD §5.3）
    proj = db.query_one("SELECT * FROM project WHERE id=?", (project_id,))
    segs = db.query("SELECT * FROM script_seg WHERE project_id=? ORDER BY seq",
                    (project_id,))
    project_file = Path(result["output"]).with_suffix(".project.json")
    project_file.write_text(json.dumps(
        {"project": proj, "segments": segs, "render": result},
        ensure_ascii=False, indent=2, default=str))
    result["project_file"] = str(project_file)
    return result


def main():
    ap = argparse.ArgumentParser(description="镜头+配音+字幕 → MP4")
    ap.add_argument("--project-id", type=int)
    ap.add_argument("--plan", help="渲染 plan JSON 文件（替代 --project-id）")
    ap.add_argument("--out")
    ap.add_argument("--mode", choices=list(MODES), default="preview")
    args = ap.parse_args()

    import sys
    prog = lambda p, m: print(f"[{p * 100:5.1f}%] {m}", file=sys.stderr)
    if args.project_id:
        result = render_project(args.project_id, args.mode, prog)
    elif args.plan:
        plan = json.loads(Path(args.plan).read_text())
        out = args.out or "recut_out.mp4"
        result = assemble(plan, out, args.mode, prog)
    else:
        ap.error("--project-id 或 --plan 必须提供一个")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
