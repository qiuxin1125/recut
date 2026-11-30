"""Skill: tts-synth — 脚本段落 → 配音音频（支持音色/语速，单段可独立重生成）。

用法（CLI）:
    python -m skills.tts_synth --text "大家好" [--voice male_calm] [--speed 1.0] [--out a.wav]
    python -m skills.tts_synth --segment-id 3        # 为某个脚本段生成并写回 DB
"""
import argparse
import json
import time
from pathlib import Path
from subprocess import TimeoutExpired
from tempfile import TemporaryDirectory
from uuid import uuid4

from app import config, db
from .common import ffmpeg_utils as ff
from .common.tts import DEFAULT_VOICE, get_tts


def synth_text(text: str, out_wav: str | None = None,
               voice: str = DEFAULT_VOICE, speed: float = 1.0, *,
               allow_silence: bool = False) -> dict:
    out_wav = out_wav or str(config.MEDIA_DIR / "audio" / f"tts_{int(time.time() * 1000)}.wav")
    return get_tts().synth(text, out_wav, voice=voice, speed=speed, allow_silence=allow_silence)


def synth_segment(segment_id: int, voice: str | None = None,
                  speed: float = 1.0, *, allow_silence: bool = False) -> dict:
    db.init_db()
    seg = db.query_one("SELECT * FROM script_seg WHERE id=?", (segment_id,))
    if not seg:
        raise ValueError(f"脚本段不存在: {segment_id}")
    voice = voice or DEFAULT_VOICE
    out = _audio_path(segment_id)
    try:
        result = synth_text(seg["text"], str(out), voice=voice, speed=speed, allow_silence=allow_silence)
        _save_audio(seg, out, result["duration"], voice)
        return {**result, "segment_id": segment_id}
    except Exception:
        out.unlink(missing_ok=True)
        raise


def import_recording(seg: dict, upload) -> None:
    out = _audio_path(seg["id"])
    try:
        with TemporaryDirectory(prefix="recut-recording-") as folder:
            source = Path(folder) / "recording"
            with source.open("wb") as target:
                while chunk := upload.read(1024 * 1024):
                    if target.tell() + len(chunk) > 25 * 1024 * 1024:
                        raise ValueError("录音不能超过 25 MB。")
                    target.write(chunk)
            try:
                ff.run([ff.FFMPEG, "-nostdin", "-v", "error", "-protocol_whitelist", "file",
                        "-format_whitelist", "wav,mp3,mov,matroska,webm,ogg,aac,flac,aiff",
                        "-i", str(source),
                        "-map", "0:a:0", "-vn", "-ar", "44100", "-ac", "1",
                        "-t", "601", str(out)], timeout=60)
            except (ff.FFmpegError, TimeoutExpired) as exc:
                raise ValueError("无法读取录音，请选择可播放的 MP3、WAV、M4A 或 WebM。") from exc
        duration = ff.duration_of(out)
        if not 0 < duration <= 600:
            raise ValueError("请使用有音轨且不超过 10 分钟的录音。")
        _save_audio(seg, out, duration, "recording")
    except Exception:
        out.unlink(missing_ok=True)
        raise


def _audio_path(segment_id: int) -> Path:
    return config.MEDIA_DIR / "audio" / f"seg_{segment_id}_{uuid4().hex}.wav"


def _save_audio(seg: dict, path: Path, duration: float, voice: str) -> None:
    with db.tx() as conn:
        changed = conn.execute(
            """UPDATE script_seg SET audio_path=?, audio_duration=?, voice=?
               WHERE id=? AND project_id=? AND seq=? AND text=? AND audio_path IS ?""",
            (str(path), duration, voice, seg["id"], seg["project_id"], seg["seq"], seg["text"], seg["audio_path"]))
        if not changed.rowcount:
            raise ValueError("保存录音时发现脚本或配音已有变化，请重新打开项目。")


def main():
    ap = argparse.ArgumentParser(description="文本/脚本段 → TTS 音频")
    ap.add_argument("--text")
    ap.add_argument("--segment-id", type=int)
    ap.add_argument("--voice", default=DEFAULT_VOICE)
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--out")
    args = ap.parse_args()
    if args.segment_id:
        result = synth_segment(args.segment_id, args.voice, args.speed)
    elif args.text:
        result = synth_text(args.text, args.out, args.voice, args.speed)
    else:
        ap.error("--text 或 --segment-id 必须提供一个")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
