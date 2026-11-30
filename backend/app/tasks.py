"""进程内任务队列（ADR 0002）：线程池执行长任务，状态落 SQLite task 表。"""
import json
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import db

_executor = ThreadPoolExecutor(max_workers=2)


def _update(task_id: str, **fields):
    sets = ", ".join(f"{k}=?" for k in fields)
    db.execute(f"UPDATE task SET {sets}, updated_at=CURRENT_TIMESTAMP WHERE id=?",
               (*fields.values(), task_id))


def submit(kind: str, payload: dict, fn) -> str:
    """fn(payload, progress) -> result_dict；progress(0..1, msg)。返回 task_id。"""
    task_id = uuid.uuid4().hex[:12]
    db.execute(
        "INSERT INTO task(id,kind,status,payload_json) VALUES(?,?,'queued',?)",
        (task_id, kind, json.dumps(payload, ensure_ascii=False)))

    def runner():
        _update(task_id, status="running")
        try:
            def progress(p, msg=""):
                _update(task_id, progress=round(float(p), 3), message=str(msg))
            result = fn(payload, progress)
            _update(task_id, status="done", progress=1.0,
                    result_json=json.dumps(result or {}, ensure_ascii=False, default=str))
        except Exception as e:
            traceback.print_exc()
            _update(task_id, status="failed", error=f"{type(e).__name__}: {e}")

    _executor.submit(runner)
    return task_id


def get(task_id: str) -> dict | None:
    t = db.query_one("SELECT * FROM task WHERE id=?", (task_id,))
    if t:
        t["result"] = db.jloads(t.pop("result_json"), {})
        t.pop("payload_json", None)
    return t


def recover_stale():
    """启动时把上次进程遗留的 running/queued 任务标记为失败（任务不跨进程恢复）。"""
    db.execute("UPDATE task SET status='failed', error='后端重启，任务中断' "
               "WHERE status IN ('queued','running')")
    db.execute("UPDATE episode SET tag_status='failed' WHERE tag_status='tagging'")
