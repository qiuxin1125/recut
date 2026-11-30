"""端到端管线测试：示例视频 → 打标 → 脚本 → 检索 → 配音 → 合成 MP4。

直接运行：../.venv/bin/python tests/test_pipeline_e2e.py
不需要任何 API Key（离线 mock 模式，见 ADR 0001）。
"""
import json
from io import BytesIO
import os
import sys
from pathlib import Path
from tempfile import mkdtemp

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

if __name__ == "__main__":
    os.environ["RECUT_OFFLINE"] = "1"
    os.environ["RECUT_DATA_DIR"] = mkdtemp(prefix="recut-demo-")

from app import config, db  # noqa: E402
from app.seed import seed_all  # noqa: E402
from skills import (pull_and_tag, script_gen, shot_search,  # noqa: E402
                    tts_synth, video_assemble)
from skills.common import ffmpeg_utils as ff  # noqa: E402
from tests.make_sample_video import make  # noqa: E402


def main():
    db.init_db()
    seed_all()

    # 0. 准备测试剧目 + 示例视频
    show_id = db.execute("INSERT INTO show(title) VALUES(?)", ("合成示例",))
    video = str(config.MEDIA_DIR / "uploads" / "sample_episode.mp4")
    if not Path(video).exists():
        print("== 生成示例视频（8 场景 60s）...")
        make(video)
    ep = db.query_one(
        "SELECT * FROM episode WHERE show_id=? AND video_path=?",
        (show_id, video))
    ep_id = ep["id"] if ep else db.execute(
        "INSERT INTO episode(show_id,episode_no,video_path) VALUES(?,?,?)",
        (show_id, 1, video))

    # 1. pull-and-tag
    print("== [1/5] pull-and-tag：切分合成素材，添加人工镜头描述")
    shots = pull_and_tag.run(video, ep_id, show_id)
    assert len(shots) >= 4, f"镜头数过少: {len(shots)}"
    assert all(not shot["description"] for shot in shots), "离线切分不得生成虚构标签"
    assert not shot_search.run(show_id, "合成色块")
    for shot in shots:
        label = f"合成色块 {shot['start']:g} 秒起"
        db.execute("UPDATE shot SET description=? WHERE id=?", (label, shot["shot_id"]))
    assert not shot_search.run(show_id, "陌生人物跑步")
    print(f"   ✓ {len(shots)} 个切分镜头，人工描述已保存")

    # 2. script-gen
    print("== [2/5] script-gen：生成带卡点脚本")
    angle = "用颜色和画面变化讲一个观察练习"
    sresult = script_gen.run(show_id, "drama_recap", angle)
    segs = sresult["segments"]
    assert len(segs) >= 4, f"脚本段过少: {len(segs)}"
    cues = [s for s in segs if s["cue_text"]]
    assert cues, "没有解析到任何 [[卡点]]"
    print(f"   ✓ {len(segs)} 段（provider={sresult['provider']}），"
          f"卡点示例: [[{cues[0]['cue_text'][:30]}]]")

    # 3. shot-search
    print("== [3/5] shot-search：卡点 → Top5 候选镜头")
    cands = shot_search.run(show_id, cues[0]["cue_text"], top_k=5)
    assert cands, "检索结果为空"
    print(f"   ✓ Top{len(cands)}，最高分 {cands[0]['score']}: "
          f"{cands[0]['description'][:40]}")

    # 4. tts-synth（写入项目后逐段配音）
    print("== [4/5] tts-synth：逐段配音")
    pid = db.execute(
        "INSERT INTO project(name,show_id,template_id,creative_angle,script_md)"
        " VALUES(?,?,?,?,?)",
        ("E2E测试项目", show_id, "drama_recap", angle,
         sresult["script_md"]))
    for seg in segs:
        matched = shot_search.run(show_id, seg["cue_text"] or seg["text"][:30],
                                  top_k=2)
        db.execute(
            "INSERT INTO script_seg(project_id,seq,section,text,cue_text,"
            "picked_shot_ids) VALUES(?,?,?,?,?,?)",
            (pid, seg["seq"], seg["section"], seg["text"], seg["cue_text"],
             json.dumps([c["shot_id"] for c in matched])))
    seg_rows = db.query("SELECT * FROM script_seg WHERE project_id=?", (pid,))
    sample_recording = config.MEDIA_DIR / "audio" / "sample-recording.wav"
    ff.run([ff.FFMPEG, "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", str(sample_recording)])
    first = seg_rows[0]
    tts_synth.import_recording(first, BytesIO(sample_recording.read_bytes()))
    recorded = db.query_one("SELECT * FROM script_seg WHERE id=?", (first["id"],))
    assert recorded["voice"] == "recording" and recorded["audio_duration"] == 2
    try:
        tts_synth.import_recording(recorded, BytesIO(b"unreadable recording"))
    except ValueError:
        pass
    else:
        raise AssertionError("损坏录音被错误接受")
    assert db.query_one("SELECT audio_path FROM script_seg WHERE id=?", (first["id"],))["audio_path"] == recorded["audio_path"]
    for seg in seg_rows[1:]:
        r = tts_synth.synth_segment(seg["id"], allow_silence=True)
        assert r["duration"] > 0
    print(f"   ✓ {len(seg_rows)} 段配音完成"
          f"（provider={tts_synth.get_tts().provider}）")

    # 5. video-assemble
    print("== [5/5] video-assemble：渲染 720p 预览")
    result = video_assemble.render_project(pid, "preview")
    out = result["output"]
    assert Path(out).exists() and result["duration"] > 5
    assert ff.has_audio(out), "输出视频没有音轨"
    assert Path(result["srt"]).exists(), "SRT 字幕未生成"
    print(f"   ✓ 输出 {out}")
    print(f"   ✓ 时长 {result['duration']:.1f}s，分辨率 {result['resolution']}，"
          f"含音轨与 SRT 字幕")
    print("\n✅ 端到端管线全部通过（5/5）")
    return out


if __name__ == "__main__":
    main()
