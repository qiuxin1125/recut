"""FFmpeg/FFprobe 封装：探测、转场检测、抽帧、剪辑、合成。"""
import re
import shutil
import subprocess
from pathlib import Path

FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
FFPROBE = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"


class FFmpegError(RuntimeError):
    pass


def run(args: list[str], timeout: int = 1800) -> str:
    """执行 ffmpeg/ffprobe 命令，返回 stderr+stdout 文本（ffmpeg 的信息走 stderr）。"""
    proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise FFmpegError(f"{' '.join(args[:6])}... failed:\n{proc.stderr[-2000:]}")
    return proc.stderr + proc.stdout


def duration_of(path: str) -> float:
    out = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        raise FFmpegError(f"无法读取时长: {path} ({out.stderr.strip()[:200]})")


def has_audio(path: str) -> bool:
    out = subprocess.run(
        [FFPROBE, "-v", "error", "-select_streams", "a", "-show_entries",
         "stream=index", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True)
    return bool(out.stdout.strip())


def detect_scene_changes(path: str, threshold: float = 0.30) -> list[float]:
    """返回转场时间点列表（秒）。"""
    out = run([FFMPEG, "-i", str(path), "-vf",
               f"select='gt(scene,{threshold})',showinfo",
               "-f", "null", "-"])
    times = []
    for m in re.finditer(r"pts_time:([0-9]+\.?[0-9]*)", out):
        times.append(float(m.group(1)))
    return sorted(set(times))


def extract_frame(path: str, at_sec: float, out_jpg: str, width: int = 480) -> str:
    Path(out_jpg).parent.mkdir(parents=True, exist_ok=True)
    run([FFMPEG, "-y", "-ss", f"{max(at_sec, 0):.3f}", "-i", str(path),
         "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "4", str(out_jpg)])
    return out_jpg


def cut_clip(src: str, start: float, end: float, out_path: str,
             width: int, height: int, crf: int = 28, fps: int = 25) -> str:
    """剪出 [start,end) 片段并统一分辨率/帧率（无音轨，音频由配音轨提供）。"""
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    vf = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
          f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,fps={fps},setsar=1")
    run([FFMPEG, "-y", "-ss", f"{start:.3f}", "-i", str(src),
         "-t", f"{end - start:.3f}", "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", str(crf), "-pix_fmt", "yuv420p", str(out_path)])
    return out_path


def concat_videos(clips: list[str], out_path: str, crf: int = 28) -> str:
    """concat demuxer 拼接（输入已统一编码参数，直接 copy）。"""
    list_file = Path(out_path).with_suffix(".txt")
    list_file.write_text("".join(f"file '{Path(c).resolve()}'\n" for c in clips))
    try:
        run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
             "-c", "copy", str(out_path)])
    finally:
        list_file.unlink(missing_ok=True)
    return out_path


def pad_video_to(src: str, target_sec: float, out_path: str) -> str:
    """末帧克隆延长视频到目标时长，再精确裁到 target_sec。"""
    run([FFMPEG, "-y", "-i", str(src), "-vf",
         f"tpad=stop_mode=clone:stop_duration={target_sec + 2:.3f},trim=0:{target_sec:.3f}",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
         "-pix_fmt", "yuv420p", str(out_path)])
    return out_path


def concat_audios(audios: list[str], out_path: str) -> str:
    """统一重采样后拼接音频为单条 m4a。"""
    inputs = []
    for a in audios:
        inputs += ["-i", str(a)]
    n = len(audios)
    filt = "".join(f"[{i}:a]aresample=44100,aformat=channel_layouts=mono[a{i}];"
                   for i in range(n))
    filt += "".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[out]"
    run([FFMPEG, "-y", *inputs, "-filter_complex", filt, "-map", "[out]",
         "-c:a", "aac", "-b:a", "128k", str(out_path)])
    return out_path


def mux(video: str, audio: str, out_path: str) -> str:
    run([FFMPEG, "-y", "-i", str(video), "-i", str(audio),
         "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
         "-shortest", str(out_path)])
    return out_path


def silence_wav(duration: float, out_path: str) -> str:
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    run([FFMPEG, "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
         "-t", f"{max(duration, 0.5):.3f}", str(out_path)])
    return out_path


def to_wav(src: str, out_path: str, speed: float = 1.0) -> str:
    """任意音频转 wav，可调语速（atempo 0.5-2.0）。"""
    args = [FFMPEG, "-y", "-i", str(src)]
    if abs(speed - 1.0) > 1e-3:
        args += ["-filter:a", f"atempo={speed:.2f}"]
    args += ["-ar", "44100", "-ac", "1", str(out_path)]
    run(args)
    return out_path


def fmt_srt_time(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
