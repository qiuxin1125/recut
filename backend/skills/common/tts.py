"""使用豆包 TTS 或 macOS 系统语音生成旁白。"""
import base64
import os
import platform
import shutil
import subprocess
import uuid
from pathlib import Path

from app import config
from . import ffmpeg_utils as ff

# 三个预置音色（PRD §5.3）：豆包 voice_type 与 macOS say 音色的映射
VOICES = {
    "male_calm":    {"label": "男声·沉稳", "doubao": "zh_male_yuanboxiaoshu_moon_bigtts", "say": "Tingting"},
    "female_lively": {"label": "女声·活泼", "doubao": "zh_female_shuangkuaisisi_moon_bigtts", "say": "Tingting"},
    "neutral_story": {"label": "中性·叙事", "doubao": "zh_male_jingqiangkanye_moon_bigtts", "say": "Tingting"},
}
DEFAULT_VOICE = "male_calm"
CHARS_PER_SEC = 4.0  # 静音降级时的时长估算


class NarrationUnavailable(ValueError):
    pass


class TTSClient:
    def __init__(self):
        if os.environ.get("RECUT_TTS") == "manual":
            self.provider = "unavailable"
        elif config.VOLC_TTS_APPID and config.VOLC_TTS_TOKEN:
            self.provider = "doubao"
        elif platform.system() == "Darwin" and shutil.which("say"):
            self.provider = "say"
        else:
            self.provider = "unavailable"

    def synth(self, text: str, out_wav: str,
              voice: str = DEFAULT_VOICE, speed: float = 1.0, *,
              allow_silence: bool = False) -> dict:
        """合成一段文本，返回 {path, duration, provider}。"""
        Path(out_wav).parent.mkdir(parents=True, exist_ok=True)
        provider = self.provider
        if not text.strip():
            raise NarrationUnavailable("这一段还没有旁白文字，请先编辑脚本。")
        try:
            if provider == "doubao":
                self._doubao(text, out_wav, voice, speed)
            elif provider == "say":
                self._say(text, out_wav, speed)
            else:
                raise NarrationUnavailable("没有可用的自动配音，请导入本段录音。")
            duration = ff.duration_of(out_wav)
            if duration <= 0:
                raise NarrationUnavailable("自动配音未生成可播放的录音。")
        except Exception as exc:
            if not allow_silence:
                if isinstance(exc, NarrationUnavailable):
                    raise
                raise NarrationUnavailable("自动配音失败，可以重试或导入本段录音。") from exc
            provider = "silence"
            ff.silence_wav(len(text) / CHARS_PER_SEC / speed, out_wav)
            duration = ff.duration_of(out_wav)
        finally:
            for suffix in (".mp3", ".aiff"):
                Path(out_wav + suffix).unlink(missing_ok=True)
        return {"path": out_wav, "duration": duration, "provider": provider}

    def _doubao(self, text: str, out_wav: str, voice: str, speed: float):
        import httpx
        resp = httpx.post(
            "https://openspeech.bytedance.com/api/v1/tts",
            headers={"Authorization": f"Bearer;{config.VOLC_TTS_TOKEN}"},
            json={
                "app": {"appid": config.VOLC_TTS_APPID,
                        "token": config.VOLC_TTS_TOKEN,
                        "cluster": config.VOLC_TTS_CLUSTER},
                "user": {"uid": "recut"},
                "audio": {"voice_type": VOICES.get(voice, VOICES[DEFAULT_VOICE])["doubao"],
                          "encoding": "mp3", "speed_ratio": speed},
                "request": {"reqid": uuid.uuid4().hex, "text": text,
                            "operation": "query"},
            },
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("code") not in (0, 3000):
            raise RuntimeError(f"豆包 TTS 错误: {data.get('message')}")
        tmp_mp3 = out_wav + ".mp3"
        Path(tmp_mp3).write_bytes(base64.b64decode(data["data"]))
        ff.to_wav(tmp_mp3, out_wav)
        Path(tmp_mp3).unlink(missing_ok=True)

    def _say(self, text: str, out_wav: str, speed: float):
        tmp_aiff = out_wav + ".aiff"
        # 中文播报基准约 200 字/分钟，speed 调节
        subprocess.run(["say", "-v", "Tingting", "-r", str(int(200 * speed)),
                        "-o", tmp_aiff, text], check=True, timeout=300)
        ff.to_wav(tmp_aiff, out_wav)
        Path(tmp_aiff).unlink(missing_ok=True)


_tts: TTSClient | None = None


def get_tts() -> TTSClient:
    global _tts
    if _tts is None:
        _tts = TTSClient()
    return _tts
