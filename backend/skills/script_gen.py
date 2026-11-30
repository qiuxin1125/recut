"""Skill: script-gen — 剧目 + 范式 + 创意角度 → 带 [[卡点]] 的解说脚本 Markdown。

用法（CLI）:
    python -m skills.script_gen --show-id 1 --template drama_recap --angle "用《狂飙》讲职场厚黑学"

LLM 可用时走 Claude/豆包 + 范式库 RAG；否则用确定性模板生成器（ADR 0001）。
"""
import argparse
import json
import re

from app import db
from .common.llm import get_llm

CUE_RE = re.compile(r"\[\[(.+?)\]\]")

_SYSTEM = """你是 B 站百万粉的剧情解说 UP 主的金牌编剧。你写的脚本口语化、有钩子、节奏快，
擅长把剧情素材和一个独特的"创意角度"结合。"""

_PROMPT = """请为下面的二创视频写一篇完整解说脚本。

## 剧目信息
{show_block}

## 二创范式（必须遵循其结构与节奏）
{template_block}

## 创意角度（视频的灵魂，整篇必须围绕它展开）
{angle}

## 可用镜头素材（节选，写卡点时尽量贴近这些画面）
{shots_block}

## 输出要求
1. Markdown 格式，用三个二级标题分节：`## 钩子`、`## 正文`、`## 收尾`
2. 正文分 4-6 个自然段，每个自然段是一个"脚本段"
3. **每个自然段的末尾**必须有且仅有一个卡点标记，格式为 `[[镜头画面描述]]`，
   描述要具体可检索（人物+动作+情绪），例如 `[[主角第一次愤怒的特写]]`
4. 总字数 800-1000 字（5 分钟视频），口语化，不要书面腔
5. 只输出脚本本身，不要解释"""


def _show_block(show: dict) -> str:
    meta = db.jloads(show.get("meta_json"), {})
    lines = [f"剧名：《{show['title']}》（{show.get('year', '')}，{show.get('genre', '')}，豆瓣 {show.get('douban_score', '')}）"]
    if meta.get("synopsis"):
        lines.append(f"剧情概要：{meta['synopsis']}")
    if meta.get("bridges"):
        lines.append(f"经典桥段：{('、'.join(meta['bridges']))}")
    if meta.get("cast"):
        lines.append(f"主演：{('、'.join(meta['cast']))}")
    return "\n".join(lines)


def parse_script(md: str) -> list[dict]:
    """把脚本 Markdown 解析为段落列表 [{seq, section, text, cue_text}]。

    约定：## 标题切换 section；空行分段；每段第一个 [[..]] 为卡点。
    """
    section = "body"
    segs = []
    for block in re.split(r"\n\s*\n", md.strip()):
        block = block.strip()
        if not block:
            continue
        m = re.match(r"^#{1,3}\s*(.+)$", block.splitlines()[0])
        if m:
            title = m.group(1).strip()
            if "钩" in title or "hook" in title.lower():
                section = "hook"
            elif "收" in title or "结" in title or "end" in title.lower():
                section = "ending"
            else:
                section = "body"
            rest = "\n".join(block.splitlines()[1:]).strip()
            if not rest:
                continue
            block = rest
        cues = CUE_RE.findall(block)
        text = CUE_RE.sub("", block).strip()
        if not text and not cues:
            continue
        segs.append({"seq": len(segs), "section": section,
                     "text": text, "cue_text": cues[0] if cues else ""})
    return segs


def _mock_script(show: dict, template: dict, angle: str, shots: list[dict]) -> str:
    """离线模板生成器：结构完整、卡点取自真实镜头描述，用于无 Key 跑通全链路。"""
    title = show["title"]
    meta = db.jloads(show.get("meta_json"), {})
    bridges = meta.get("bridges") or ["开场", "转折", "高潮", "结局"]
    cue_pool = [s["description"] for s in shots] or [f"《{title}》高光画面"]

    def cue(i):
        return cue_pool[i % len(cue_pool)]

    paras = [
        "## 钩子",
        f"如果我告诉你，《{title}》其实是一部讲透了「{angle}」的教科书，你信吗？"
        f"别急着划走，接下来五分钟，我带你重新看懂这部剧。[[{cue(0)}]]",
        "## 正文",
    ]
    for i, b in enumerate(bridges[:4]):
        paras.append(
            f"先看{['第一', '第二', '第三', '最后'][min(i, 3)]}个名场面——{b}。"
            f"表面上这是剧情推进，但放到「{angle}」的视角下，你会发现完全不一样的东西："
            f"角色的每一个选择，都在印证这个主题。注意看这个细节，"
            f"导演在这里埋了一个很多人没看出来的伏笔。[[{cue(i + 1)}]]")
    paras += [
        "## 收尾",
        f"所以回到开头的问题：《{title}》到底在讲什么？我的答案是——{angle}。"
        f"如果你也有不一样的解读，评论区聊聊。关注我，下期拆解下一部神剧。[[{cue(5)}]]",
    ]
    return "\n\n".join(paras)


def run(show_id: int, template_id: str, angle: str) -> dict:
    """返回 {script_md, segments, provider}。"""
    db.init_db()
    show = db.query_one("SELECT * FROM show WHERE id=?", (show_id,))
    if not show:
        raise ValueError(f"剧目不存在: show_id={show_id}")
    template = db.query_one("SELECT * FROM template WHERE id=?", (template_id,)) or {
        "name": "剧情解说", "body_md": "结构：钩子-起承转合-收尾。节奏：每段≤4句。"}
    shots = db.query(
        "SELECT s.description FROM shot s JOIN episode e ON s.episode_id=e.id "
        "WHERE e.show_id=? AND TRIM(COALESCE(s.description,'')) != '' "
        "AND s.description NOT LIKE '%离线占位描述%' LIMIT 40", (show_id,))

    llm = get_llm()
    if llm.available:
        prompt = _PROMPT.format(
            show_block=_show_block(show),
            template_block=template.get("body_md") or template.get("structure", ""),
            angle=angle,
            shots_block="\n".join(f"- {s['description']}" for s in shots[:30]) or "（暂无，自由发挥）",
        )
        md = llm.generate(_SYSTEM, prompt)
        provider = llm.provider
    else:
        md = _mock_script(show, template, angle, shots)
        provider = "mock"

    return {"script_md": md, "segments": parse_script(md), "provider": provider}


def main():
    ap = argparse.ArgumentParser(description="生成带 [[卡点]] 的解说脚本")
    ap.add_argument("--show-id", type=int, required=True)
    ap.add_argument("--template", default="drama_recap")
    ap.add_argument("--angle", required=True)
    args = ap.parse_args()
    result = run(args.show_id, args.template, args.angle)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
