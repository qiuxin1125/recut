"""全局配置：路径、环境变量（含 .env 加载）。"""
import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent
DATA_DIR = Path(os.environ.get("RECUT_DATA_DIR", str(ROOT_DIR / "data"))).expanduser().resolve()
MEDIA_DIR = DATA_DIR / "media"
TEMPLATE_DIR = ROOT_DIR / "data" / "templates"
VECTOR_DIR = DATA_DIR / "vectors"
DB_PATH = DATA_DIR / "recut.db"

for d in (DATA_DIR, MEDIA_DIR, TEMPLATE_DIR, VECTOR_DIR,
          MEDIA_DIR / "uploads", MEDIA_DIR / "frames",
          MEDIA_DIR / "audio", MEDIA_DIR / "renders"):
    d.mkdir(parents=True, exist_ok=True)


def _load_dotenv() -> None:
    if os.environ.get("RECUT_OFFLINE") == "1":
        return
    env_file = ROOT_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

# LLM
OFFLINE = os.environ.get("RECUT_OFFLINE") == "1"
ANTHROPIC_API_KEY = "" if OFFLINE else os.environ.get("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-4-8")
# 豆包 / 火山方舟（LLM、视觉、Embedding 共用一个 Key）
ARK_API_KEY = "" if OFFLINE else os.environ.get("ARK_API_KEY", "")
ARK_BASE_URL = os.environ.get("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")
ARK_LLM_MODEL = os.environ.get("ARK_LLM_MODEL", "doubao-1-5-pro-32k-250115")
ARK_VISION_MODEL = os.environ.get("ARK_VISION_MODEL", "doubao-1-5-vision-pro-32k-250115")
ARK_EMBED_MODEL = os.environ.get("ARK_EMBED_MODEL", "doubao-embedding-text-240715")
# 豆包 TTS（火山语音）
VOLC_TTS_APPID = os.environ.get("VOLC_TTS_APPID", "")
VOLC_TTS_TOKEN = "" if OFFLINE else os.environ.get("VOLC_TTS_TOKEN", "")
VOLC_TTS_CLUSTER = os.environ.get("VOLC_TTS_CLUSTER", "volcano_tts")

# 抽帧/检索参数
SCENE_THRESHOLD = float(os.environ.get("SCENE_THRESHOLD", "0.30"))
MIN_SHOT_SEC = float(os.environ.get("MIN_SHOT_SEC", "1.5"))
MAX_SHOT_SEC = float(os.environ.get("MAX_SHOT_SEC", "15"))
EMBED_DIM = 512  # 哈希降级 Embedding 的维度
