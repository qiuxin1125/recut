"""创作工作台核心 API：项目、脚本生成/编辑、镜头匹配、配音、渲染导出。"""
import json
from collections import defaultdict, deque

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .. import db, demo, tasks
from skills import script_gen, shot_search, tts_synth, video_assemble
from skills.common.ffmpeg_utils import FFmpegError
from skills.common.tts import get_tts

router = APIRouter(prefix="/api", tags=["projects"])

@router.post("/demo")
def sample_project():
    try:
        return {"id": demo.open_project()}
    except (FFmpegError, FileNotFoundError) as exc:
        raise HTTPException(503, "示例需要可用的 FFmpeg，请检查本地安装。") from exc


def _seg_out(seg: dict) -> dict:
    seg["picked_shot_ids"] = db.jloads(seg["picked_shot_ids"])
    seg["candidates"] = db.jloads(seg.pop("candidates_json"))
    seg["selected_shots"] = []
    for shot_id in seg["picked_shot_ids"]:
        shot = db.query_one(
            """SELECT s.id AS shot_id, ep.id AS episode_id, ep.episode_no, s.start_sec AS start, s.end_sec AS end,
                      s.description, s.thumb_path
               FROM shot s JOIN episode ep ON ep.id=s.episode_id
               JOIN project p ON p.show_id=ep.show_id
               WHERE s.id=? AND p.id=?""", (shot_id, seg["project_id"]))
        if shot:
            seg["selected_shots"].append(shot)
    return seg


def _project_detail(p: dict) -> dict:
    p["segments"] = [_seg_out(s) for s in db.query(
        "SELECT * FROM script_seg WHERE project_id=? ORDER BY seq", (p["id"],))]
    p["show"] = db.query_one("SELECT id,title,year,genre FROM show WHERE id=?",
                             (p["show_id"],))
    p["exports"] = db.query(
        "SELECT * FROM export WHERE project_id=? ORDER BY id DESC", (p["id"],))
    return p


@router.get("/templates")
def list_templates():
    rows = db.query("SELECT * FROM template ORDER BY id")
    for r in rows:
        r["rhythm"] = db.jloads(r.pop("rhythm_json"), {})
    return rows


@router.get("/projects")
def list_projects():
    rows = db.query(
        "SELECT p.*, s.title AS show_title FROM project p "
        "LEFT JOIN show s ON p.show_id=s.id ORDER BY p.id DESC")
    for p in rows:
        p["segment_count"] = db.query_one(
            "SELECT COUNT(*) c FROM script_seg WHERE project_id=?", (p["id"],))["c"]
    return rows


class ProjectIn(BaseModel):
    name: str
    show_id: int
    template_id: str
    creative_angle: str


@router.post("/projects")
def create_project(body: ProjectIn):
    if len(body.creative_angle) > 100:
        raise HTTPException(400, "创意角度不能超过 100 字")
    pid = db.execute(
        "INSERT INTO project(name,show_id,template_id,creative_angle)"
        " VALUES(?,?,?,?)",
        (body.name, body.show_id, body.template_id, body.creative_angle))
    return get_project(pid)


@router.get("/projects/{pid}")
def get_project(pid: int):
    p = db.query_one("SELECT * FROM project WHERE id=?", (pid,))
    if not p:
        raise HTTPException(404, "项目不存在")
    return _project_detail(p)


def _save_script(pid: int, script_md: str, segments: list[dict], keep_assets: bool):
    with db.tx() as conn:
        conn.execute(
            "UPDATE project SET script_md=?, status='drafting', updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (script_md, pid))
        old = [dict(s) for s in conn.execute(
            "SELECT * FROM script_seg WHERE project_id=? ORDER BY seq", (pid,))]
        exact = defaultdict(deque)
        by_position = {s["seq"]: s for s in old} if keep_assets else {}
        for s in by_position.values():
            exact[s["cue_text"], s["text"]].append(s)

        for seg in segments:
            matches = exact[seg["cue_text"], seg["text"]]
            if matches:
                previous = matches.popleft()
            else:
                previous = by_position.get(seg["seq"], {})
            shots = previous if previous.get("cue_text") == seg["cue_text"] else {}
            audio = previous if previous.get("text") == seg["text"] else {}
            conn.execute(
                "INSERT INTO script_seg(project_id,seq,section,text,cue_text,"
                "picked_shot_ids,candidates_json,audio_path,audio_duration,voice)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                (pid, seg["seq"], seg["section"], seg["text"], seg["cue_text"],
                 shots.get("picked_shot_ids", "[]"), shots.get("candidates_json", "[]"),
                 audio.get("audio_path"), audio.get("audio_duration"), audio.get("voice")))
        conn.executemany("DELETE FROM script_seg WHERE id=?", [(s["id"],) for s in old])


@router.post("/projects/{pid}/script/generate")
def generate_script(pid: int):
    p = get_project(pid)
    result = script_gen.run(p["show_id"], p["template_id"], p["creative_angle"])
    _save_script(pid, result["script_md"], result["segments"], keep_assets=False)
    return {**get_project(pid), "provider": result["provider"]}


class ScriptIn(BaseModel):
    script_md: str


@router.put("/projects/{pid}/script")
def save_script(pid: int, body: ScriptIn):
    get_project(pid)
    segments = script_gen.parse_script(body.script_md)
    _save_script(pid, body.script_md, segments, keep_assets=True)
    return get_project(pid)


@router.post("/projects/{pid}/match")
def match_all(pid: int, top_k: int = 5):
    """为所有有卡点的脚本段检索 Top5 候选镜头（PRD §5.3 镜头匹配）。"""
    p = get_project(pid)
    if not p["segments"]:
        raise HTTPException(400, "请先生成脚本")
    for seg in p["segments"]:
        if not seg["cue_text"]:
            continue
        cands = shot_search.run(p["show_id"], seg["cue_text"], top_k)
        db.execute("UPDATE script_seg SET candidates_json=? WHERE id=?",
                   (json.dumps(cands, ensure_ascii=False), seg["id"]))
    db.execute("UPDATE project SET status='matching', "
               "updated_at=CURRENT_TIMESTAMP WHERE id=?", (pid,))
    return get_project(pid)


@router.post("/segments/{seg_id}/match")
def match_segment(seg_id: int, top_k: int = 5, refresh: bool = False):
    """单段重新检索；refresh=true 时排除当前候选（"再来一组"）。"""
    seg = db.query_one("SELECT * FROM script_seg WHERE id=?", (seg_id,))
    if not seg:
        raise HTTPException(404, "脚本段不存在")
    p = db.query_one("SELECT * FROM project WHERE id=?", (seg["project_id"],))
    exclude = [c["shot_id"] for c in db.jloads(seg["candidates_json"])] if refresh else []
    if refresh:
        exclude.extend(db.jloads(seg["picked_shot_ids"]))
    cands = shot_search.run(p["show_id"], seg["cue_text"] or seg["text"][:50],
                            top_k, exclude_shot_ids=exclude)
    if refresh and not cands:
        raise HTTPException(409, "暂时没有其他候选镜头。当前候选和已选镜头已保留。")
    db.execute("UPDATE script_seg SET candidates_json=? WHERE id=?",
               (json.dumps(cands, ensure_ascii=False), seg_id))
    return _seg_out(db.query_one("SELECT * FROM script_seg WHERE id=?", (seg_id,)))


class SegmentIn(BaseModel):
    picked_shot_ids: list[int] | None = None
    cue_text: str | None = None
    text: str | None = None


@router.put("/segments/{seg_id}")
def update_segment(seg_id: int, body: SegmentIn):
    seg = db.query_one("SELECT * FROM script_seg WHERE id=?", (seg_id,))
    if not seg:
        raise HTTPException(404, "脚本段不存在")
    if body.picked_shot_ids is not None:
        existing = set(db.jloads(seg["picked_shot_ids"]))
        added = set(body.picked_shot_ids) - existing
        if len(body.picked_shot_ids) > 60:
            raise HTTPException(422, "一段旁白最多可以选 60 个镜头。")
        for shot_id in added:
            belongs = db.query_one(
                """SELECT s.id FROM shot s JOIN episode e ON e.id=s.episode_id
                   JOIN project p ON p.show_id=e.show_id
                   WHERE s.id=? AND p.id=?""", (shot_id, seg["project_id"]))
            if not belongs:
                raise HTTPException(409, "镜头已不可用或属于其他片库，请重新选片。")
        db.execute("UPDATE script_seg SET picked_shot_ids=? WHERE id=?",
                   (json.dumps(list(dict.fromkeys(body.picked_shot_ids))), seg_id))
    if body.cue_text is not None:
        db.execute("UPDATE script_seg SET cue_text=? WHERE id=?",
                   (body.cue_text, seg_id))
    if body.text is not None:
        db.execute("UPDATE script_seg SET text=?, audio_path=NULL, "
                   "audio_duration=NULL WHERE id=?", (body.text, seg_id))
    return _seg_out(db.query_one("SELECT * FROM script_seg WHERE id=?", (seg_id,)))


class TTSIn(BaseModel):
    voice: str = "male_calm"
    speed: float = Field(default=1.0, ge=0.8, le=1.2)


@router.post("/projects/{pid}/tts")
def tts_all(pid: int, body: TTSIn):
    """整项目配音（异步任务）。"""
    p = get_project(pid)
    if not p["segments"]:
        raise HTTPException(400, "请先生成脚本")
    if get_tts().provider == "unavailable":
        raise HTTPException(409, "没有可用的自动配音，请逐段导入录音。")

    def job(payload, progress):
        segs = db.query("SELECT * FROM script_seg WHERE project_id=? ORDER BY seq",
                        (pid,))
        for i, seg in enumerate(segs):
            progress(i / len(segs), f"配音 {i + 1}/{len(segs)}")
            if seg["voice"] != "recording":
                tts_synth.synth_segment(seg["id"], body.voice, body.speed)
        db.execute("UPDATE project SET status='voicing', "
                   "updated_at=CURRENT_TIMESTAMP WHERE id=?", (pid,))
        return {"segments": len(segs)}

    return {"task_id": tasks.submit("tts", {"project_id": pid}, job)}


@router.post("/segments/{seg_id}/tts")
def tts_segment(seg_id: int, body: TTSIn):
    """单段配音重生成（同步，秒级）。"""
    if not db.query_one("SELECT id FROM script_seg WHERE id=?", (seg_id,)):
        raise HTTPException(404, "脚本段不存在")
    try:
        tts_synth.synth_segment(seg_id, body.voice, body.speed)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return _seg_out(db.query_one("SELECT * FROM script_seg WHERE id=?", (seg_id,)))


@router.post("/segments/{seg_id}/recording")
def upload_recording(seg_id: int, file: UploadFile = File(...)):
    seg = db.query_one("SELECT * FROM script_seg WHERE id=?", (seg_id,))
    if not seg:
        raise HTTPException(404, "脚本段不存在")
    try:
        tts_synth.import_recording(seg, file.file)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _seg_out(db.query_one("SELECT * FROM script_seg WHERE id=?", (seg_id,)))


class RenderIn(BaseModel):
    mode: str = "preview"  # preview | export


@router.post("/projects/{pid}/render")
def render(pid: int, body: RenderIn):
    if body.mode not in video_assemble.MODES:
        raise HTTPException(400, "mode 必须是 preview 或 export")
    project = get_project(pid)
    try:
        video_assemble.build_plan_from_project(pid)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc

    def job(payload, progress):
        db.execute("UPDATE project SET status='rendering', "
                   "updated_at=CURRENT_TIMESTAMP WHERE id=?", (pid,))
        try:
            result = video_assemble.render_project(pid, body.mode, progress)
        except Exception:
            db.execute("UPDATE project SET status=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                       (project["status"], pid))
            raise
        db.execute("UPDATE project SET status='done', "
                   "updated_at=CURRENT_TIMESTAMP WHERE id=?", (pid,))
        return result

    return {"task_id": tasks.submit("render", {"project_id": pid,
                                               "mode": body.mode}, job)}
