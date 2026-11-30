"""可选的视觉打标。离线或模型失败时保留镜头，等待人工描述。"""
import base64
import json

from app import config

_PROMPT = """你是影视拉片助手。请用一句话描述这个镜头画面的内容（人物、动作、情绪氛围），\
并从给定标签中选择分类。输出 JSON：
{"description": "一句话中文描述", "emotion": "喜|怒|哀|惧|爱|恶|欲", \
"action": "对话|打斗|独处|行走|对峙|回忆", "scene": "室内|外景|特写"}
只输出 JSON。"""


class VisionTagger:
    def __init__(self):
        self.provider = "doubao" if config.ARK_API_KEY else "manual"

    def tag_frame(self, image_path: str, shot_index: int,
                  start: float, end: float) -> dict:
        if self.provider == "doubao":
            try:
                return self._doubao(image_path)
            except Exception:
                pass  # 保留真实的切分结果，由用户补充描述。
        return {"description": "", "emotion": "", "action": "", "scene": "",
                "provider": "manual"}

    def _doubao(self, image_path: str) -> dict:
        import httpx
        b64 = base64.b64encode(open(image_path, "rb").read()).decode()
        resp = httpx.post(
            f"{config.ARK_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {config.ARK_API_KEY}"},
            json={
                "model": config.ARK_VISION_MODEL,
                "max_tokens": 300,
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "image_url",
                         "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                        {"type": "text", "text": _PROMPT},
                    ],
                }],
            },
            timeout=60,
        )
        resp.raise_for_status()
        text = resp.json()["choices"][0]["message"]["content"].strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[1].rsplit("```", 1)[0]
        data = json.loads(text)
        if not isinstance(data.get("description"), str) or not data["description"].strip():
            raise ValueError("视觉模型未返回镜头描述")
        data["provider"] = "doubao"
        return data

_tagger: VisionTagger | None = None


def get_tagger() -> VisionTagger:
    global _tagger
    if _tagger is None:
        _tagger = VisionTagger()
    return _tagger
