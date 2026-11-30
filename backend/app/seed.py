"""种子数据：5 个范式模板（从 data/templates/*.md 读取）。"""
import json
import re

from . import db
from .config import TEMPLATE_DIR

def seed_templates():
    """从 data/templates/*.md 解析模板入库（文件头部 key: value，--- 之后为正文）。"""
    for md_file in sorted(TEMPLATE_DIR.glob("*.md")):
        text = md_file.read_text(encoding="utf-8")
        head, _, body = text.partition("\n---\n")
        meta = dict(
            (k.strip(), v.strip())
            for k, _, v in (line.partition(":") for line in head.splitlines())
            if k.strip() and v.strip())
        tid = meta.get("id") or re.sub(r"\W+", "_", md_file.stem)
        db.execute(
            "INSERT OR REPLACE INTO template(id,name,description,structure,rhythm_json,body_md)"
            " VALUES(?,?,?,?,?,?)",
            (tid, meta.get("name", md_file.stem), meta.get("description", ""),
             meta.get("structure", ""),
             json.dumps({"avg_shot_sec": float(meta.get("avg_shot_sec", 4)),
                         "words_per_min": int(meta.get("words_per_min", 180))}),
             body.strip()))


def seed_all():
    seed_templates()
