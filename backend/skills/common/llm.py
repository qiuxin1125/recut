"""LLM 客户端：Claude 优先，豆包方舟次之，无 Key 时 available=False（由调用方走模板降级）。"""
import json

from app import config


class LLMClient:
    """generate(system, prompt) -> str。provider: claude | doubao | none"""

    def __init__(self):
        self.provider = "none"
        self._anthropic = None
        if config.ANTHROPIC_API_KEY:
            try:
                import anthropic
                self._anthropic = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
                self.provider = "claude"
            except ImportError:
                pass
        if self.provider == "none" and config.ARK_API_KEY:
            self.provider = "doubao"

    @property
    def available(self) -> bool:
        return self.provider != "none"

    def generate(self, system: str, prompt: str, max_tokens: int = 8000) -> str:
        if self.provider == "claude":
            return self._claude(system, prompt, max_tokens)
        if self.provider == "doubao":
            return self._doubao(system, prompt, max_tokens)
        raise RuntimeError("没有可用的 LLM provider（未配置 ANTHROPIC_API_KEY / ARK_API_KEY）")

    def _claude(self, system: str, prompt: str, max_tokens: int) -> str:
        resp = self._anthropic.messages.create(
            model=config.CLAUDE_MODEL,
            max_tokens=max_tokens,
            thinking={"type": "adaptive"},
            system=system,
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(b.text for b in resp.content if b.type == "text")

    def _doubao(self, system: str, prompt: str, max_tokens: int) -> str:
        import httpx
        resp = httpx.post(
            f"{config.ARK_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {config.ARK_API_KEY}"},
            json={
                "model": config.ARK_LLM_MODEL,
                "max_tokens": max_tokens,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    def generate_json(self, system: str, prompt: str, max_tokens: int = 4000):
        """要求模型输出 JSON 并解析；剥掉可能的 ```json 围栏。"""
        text = self.generate(system, prompt + "\n\n只输出 JSON，不要任何其他文字。", max_tokens)
        text = text.strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[1].rsplit("```", 1)[0]
        return json.loads(text)


_client: LLMClient | None = None


def get_llm() -> LLMClient:
    global _client
    if _client is None:
        _client = LLMClient()
    return _client
