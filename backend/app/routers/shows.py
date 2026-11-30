"""选片库与剧目管理：CRUD、AI 推荐二创角度、剧集登记与拉片打标。"""
import shutil
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .. import db, tasks
from ..config import MEDIA_DIR
from skills import pull_and_tag
from skills.common.llm import get_llm

router = APIRouter(prefix="/api", tags=["shows"])


def _show_with_stats(s: dict) -> dict:
    s["meta"] = db.jloads(s.pop("meta_json"), {})
    eps = db.query("SELECT * FROM episode WHERE show_id=? ORDER BY episode_no",
                   (s["id"],))
    s["episodes"] = eps
    s["episode_count"] = len(eps)
    s["tagged_count"] = sum(1 for e in eps if e["tag_status"] == "done")
    s["shot_count"] = db.query_one(
        "SELECT COUNT(*) c FROM shot s JOIN episode e ON s.episode_id=e.id "
        "WHERE e.show_id=?", (s["id"],))["c"]
    s["ready"] = s["shot_count"] > 0
    return s


@router.get("/shows")
def list_shows(category: str | None = None):
    if category:
        rows = db.query("SELECT * FROM show WHERE category=? ORDER BY douban_score DESC",
                        (category,))
    else:
        rows = db.query("SELECT * FROM show ORDER BY id")
    return [_show_with_stats(s) for s in rows]


class ShowIn(BaseModel):
    title: str
    year: int | None = None
    genre: str | None = None
    douban_score: float | None = None
    category: str = "old_new_take"
    meta: dict = {}


@router.post("/shows")
def create_show(body: ShowIn):
    import json
    title = body.title.strip()
    if not 1 <= len(title) <= 100:
        raise HTTPException(422, "片库名称须为 1 至 100 个字符")
    sid = db.execute(
        "INSERT INTO show(title,year,genre,douban_score,category,meta_json)"
        " VALUES(?,?,?,?,?,?)",
        (title, body.year, body.genre, body.douban_score, body.category,
         json.dumps(body.meta, ensure_ascii=False)))
    return get_show(sid)


@router.get("/shows/{show_id}")
def get_show(show_id: int):
    s = db.query_one("SELECT * FROM show WHERE id=?", (show_id,))
    if not s:
        raise HTTPException(404, "剧目不存在")
    return _show_with_stats(s)


@router.post("/shows/{show_id}/recommend-angles")
def recommend_angles(show_id: int):
    """AI 推荐 3-5 个未饱和的二创角度（PRD §5.2 剧目卡片）。"""
    s = get_show(show_id)
    llm = get_llm()
    if llm.available:
        try:
            angles = llm.generate_json(
                "你是 B 站二创选题策划，擅长找未被做烂的切入角度。",
                f"为剧目《{s['title']}》（{s['genre']}，{s['meta'].get('synopsis', '')}）"
                f"推荐 5 个适合做剧情解说的二创创意角度。要求角度新颖、不超过 20 字。"
                f'输出 JSON 数组，如 ["用XX讲职场厚黑学", ...]')
            return {"angles": angles[:5], "provider": llm.provider}
        except Exception:
            pass
    tags = s["meta"].get("tags", ["人性", "时代"])
    title = s["title"]
    return {"angles": [
        f"用《{title}》讲{tags[0] if tags else '人性'}生存法则",
        f"《{title}》里被忽略的 5 个细节伏笔",
        f"从配角视角重看《{title}》",
        f"《{title}》的{tags[1] if len(tags) > 1 else '叙事'}密码",
        f"假如《{title}》的主角做了另一个选择",
    ], "provider": "mock"}


@router.post("/shows/{show_id}/episodes")
async def add_episode(show_id: int, episode_no: int = Form(...),
                      video_path: str = Form(None),
                      file: UploadFile = File(None)):
    """登记一集视频：提供本地路径，或直接上传文件。"""
    get_show(show_id)
    if file is not None:
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in {".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi", ".mpeg", ".mpg"}:
            raise HTTPException(422, "请选择常见格式的视频，例如 MP4、MOV、WebM 或 MKV")
        dest = MEDIA_DIR / "uploads" / f"show{show_id}_ep{episode_no}_{uuid4().hex}{suffix}"
        with dest.open("wb") as f:
            shutil.copyfileobj(file.file, f)
        video_path = str(dest)
    if not video_path or not Path(video_path).exists():
        raise HTTPException(400, "video_path 不存在，或未上传文件")
    eid = db.execute(
        "INSERT INTO episode(show_id,episode_no,video_path,tag_status)"
        " VALUES(?,?,?,'pending')", (show_id, episode_no, video_path))
    return db.query_one("SELECT * FROM episode WHERE id=?", (eid,))


@router.post("/episodes/{episode_id}/tag")
def tag_episode(episode_id: int):
    """触发拉片打标（异步任务），返回 task_id 供轮询。"""
    with db.tx() as conn:
        claimed = conn.execute(
            "UPDATE episode SET tag_status='tagging' WHERE id=? AND tag_status IN ('pending','failed')",
            (episode_id,))
        ep = conn.execute("SELECT * FROM episode WHERE id=?", (episode_id,)).fetchone()
        if ep is None:
            raise HTTPException(404, "剧集不存在")
        if not claimed.rowcount:
            detail = "镜头已切分，可以在片库查看和编辑标注。" if ep["tag_status"] == "done" else "该素材正在切分。"
            raise HTTPException(409, detail)

    def job(payload, progress):
        try:
            shots = pull_and_tag.run(ep["video_path"], episode_id,
                                     ep["show_id"], progress)
            return {"shots": len(shots)}
        except Exception:
            db.execute("UPDATE episode SET tag_status='failed' WHERE id=?",
                       (episode_id,))
            raise

    task_id = tasks.submit("pull_and_tag", {"episode_id": episode_id}, job)
    return {"task_id": task_id}


@router.get("/episodes/{episode_id}/shots")
def episode_shots(episode_id: int):
    return db.query(
        """SELECT id AS shot_id, start_sec AS start, end_sec AS end,
                  thumb_path, CASE WHEN description LIKE '%离线占位描述%'
                                   THEN '' ELSE COALESCE(description,'') END AS description
           FROM shot WHERE episode_id=? ORDER BY start_sec, id""", (episode_id,)
    )


@router.get("/shows/{show_id}/shots")
def browse_shots(show_id: int, episode_id: int | None = None,
                 offset: int = Query(0, ge=0), limit: int = Query(24, ge=1, le=60)):
    rows = db.query("""
        SELECT s.id AS shot_id, e.id AS episode_id, e.episode_no, s.start_sec AS start,
               s.end_sec AS end, s.thumb_path,
               CASE WHEN s.description LIKE '%离线占位描述%'
                    THEN '' ELSE COALESCE(s.description, '') END AS description
        FROM shot s JOIN episode e ON e.id=s.episode_id
        WHERE e.show_id=? AND e.tag_status='done' AND (? IS NULL OR e.id=?)
        ORDER BY e.episode_no, e.id, s.start_sec, s.id LIMIT ? OFFSET ?
        """, (show_id, episode_id, episode_id, limit + 1, offset))
    return {"items": rows[:limit], "more": len(rows) > limit}


@router.get("/episodes/{episode_id}/source")
def episode_source(episode_id: int):
    ep = db.query_one("SELECT video_path FROM episode WHERE id=?", (episode_id,))
    if not ep or not ep["video_path"]:
        raise HTTPException(404, "素材不存在")
    path = Path(ep["video_path"]).resolve()
    if not path.is_relative_to((MEDIA_DIR / "uploads").resolve()) or not path.is_file():
        raise HTTPException(404, "这份素材需要上传后才能在浏览器预览")
    return FileResponse(path)


class ShotDescriptionIn(BaseModel):
    description: str


@router.put("/shots/{shot_id}/description")
def update_shot_description(shot_id: int, body: ShotDescriptionIn):
    description = body.description.strip()
    if len(description) > 240:
        raise HTTPException(422, "镜头描述最多 240 字")
    if not db.query_one("SELECT id FROM shot WHERE id=?", (shot_id,)):
        raise HTTPException(404, "镜头不存在，请刷新片库")
    db.execute("UPDATE shot SET description=?, emotion='', scene='', action='' WHERE id=?",
               (description, shot_id))
    return {"description": description}


@router.get("/tasks/{task_id}")
def get_task(task_id: str):
    t = tasks.get(task_id)
    if not t:
        raise HTTPException(404, "任务不存在")
    return t
