"""生成一个多场景示例"剧集"视频（60 秒、8 个颜色渐变场景），用于管线测试。

不依赖 drawtext 滤镜（部分 ffmpeg 构建未启用 freetype），用纯色+渐变制造转场。
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from skills.common.ffmpeg_utils import FFMPEG  # noqa: E402

COLORS = ["red", "blue", "green", "yellow", "purple", "orange", "cyan", "magenta"]


def make(out_path: str, scene_sec: float = 7.5) -> str:
    inputs, filters = [], []
    for i, color in enumerate(COLORS):
        inputs += ["-f", "lavfi", "-i",
                   f"color=c={color}:s=1280x720:r=25:d={scene_sec}"]
        # 每个场景叠加不同方向的亮度渐变，让画面帧间有差异、帧哈希互不相同
        filters.append(
            f"[{i}:v]geq=r='r(X,Y)*(0.5+0.5*X/W)':g='g(X,Y)*(0.5+0.5*Y/H)':"
            f"b='b(X,Y)*(0.6+0.4*sin(T+{i}))'[v{i}]")
    concat = "".join(f"[v{i}]" for i in range(len(COLORS)))
    filters.append(f"{concat}concat=n={len(COLORS)}:v=1:a=0[out]")
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [FFMPEG, "-y", *inputs, "-filter_complex", ";".join(filters),
         "-map", "[out]", "-c:v", "libx264", "-preset", "veryfast",
         "-pix_fmt", "yuv420p", out_path],
        check=True, capture_output=True)
    return out_path


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "sample_episode.mp4"
    print(make(out))
