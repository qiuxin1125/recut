"""SQLite 访问层：schema 初始化与轻量查询助手。"""
import json
import sqlite3
import threading
from contextlib import contextmanager

from .config import DB_PATH

_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS show (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  year INTEGER,
  genre TEXT,
  douban_score REAL,
  category TEXT,            -- 'old_new_take' | 'must_say' | 'so_bad_so_good'
  meta_json TEXT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS episode (
  id INTEGER PRIMARY KEY,
  show_id INTEGER REFERENCES show(id),
  episode_no INTEGER,
  video_path TEXT,
  duration_sec INTEGER,
  tag_status TEXT DEFAULT 'pending'   -- 'pending' | 'tagging' | 'done' | 'failed'
);
CREATE TABLE IF NOT EXISTS shot (
  id INTEGER PRIMARY KEY,
  episode_id INTEGER REFERENCES episode(id),
  start_sec REAL,
  end_sec REAL,
  description TEXT,
  emotion TEXT,
  scene TEXT,
  action TEXT,
  embedding_id TEXT,
  thumb_path TEXT
);
CREATE TABLE IF NOT EXISTS template (
  id TEXT PRIMARY KEY,      -- 如 'drama_recap'
  name TEXT,
  description TEXT,
  structure TEXT,           -- 典型结构说明
  rhythm_json TEXT,         -- 节奏参数 {"avg_shot_sec":..,"words_per_min":..}
  body_md TEXT              -- 模板正文（喂给 LLM 的范式知识）
);
CREATE TABLE IF NOT EXISTS project (
  id INTEGER PRIMARY KEY,
  name TEXT,
  show_id INTEGER,
  template_id TEXT,
  creative_angle TEXT,
  script_md TEXT,
  status TEXT DEFAULT 'drafting',  -- drafting|matching|voicing|rendering|done
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS script_seg (
  id INTEGER PRIMARY KEY,
  project_id INTEGER REFERENCES project(id),
  seq INTEGER,
  section TEXT,             -- hook | body | ending
  text TEXT,
  cue_text TEXT,
  picked_shot_ids TEXT DEFAULT '[]',
  candidates_json TEXT DEFAULT '[]',
  audio_path TEXT,
  audio_duration REAL,
  voice TEXT,
  emotion TEXT
);
CREATE TABLE IF NOT EXISTS export (
  id INTEGER PRIMARY KEY,
  project_id INTEGER,
  output_path TEXT,
  srt_path TEXT,
  kind TEXT,                -- 'preview' | 'export'
  resolution TEXT,
  duration_sec REAL,
  cost_yuan REAL DEFAULT 0,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS demo_project (
  slug TEXT PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES project(id)
);
CREATE TABLE IF NOT EXISTS task (
  id TEXT PRIMARY KEY,
  kind TEXT,
  status TEXT,              -- queued | running | done | failed
  progress REAL DEFAULT 0,
  message TEXT DEFAULT '',
  payload_json TEXT,
  result_json TEXT,
  error TEXT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""


def get_conn() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = sqlite3.connect(DB_PATH, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        _local.conn = conn
    return conn


def init_db() -> None:
    get_conn().executescript(SCHEMA)
    get_conn().commit()


@contextmanager
def tx():
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def query(sql: str, params: tuple = ()) -> list[dict]:
    rows = get_conn().execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def query_one(sql: str, params: tuple = ()) -> dict | None:
    row = get_conn().execute(sql, params).fetchone()
    return dict(row) if row else None


def execute(sql: str, params: tuple = ()) -> int:
    with tx() as conn:
        cur = conn.execute(sql, params)
        return cur.lastrowid


def jloads(s, default=None):
    try:
        return json.loads(s) if s else (default if default is not None else [])
    except (TypeError, ValueError):
        return default if default is not None else []
