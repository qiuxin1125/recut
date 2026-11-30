"""Generate a local editing example using original color clips and a test tone."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from skills.common import ffmpeg_utils as ff

from . import config, db

SLUG = "two-color-cuts-v1"
COLORS = [("red", "红色画面"), ("blue", "蓝色画面")]
SCRIPT = "蓝色在前，红色在后。[[蓝色画面]]"


def open_project() -> int:
    with db.tx() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("SELECT project_id FROM demo_project WHERE slug=?", (SLUG,)).fetchone()
        if existing:
            return existing["project_id"]

        directory = config.MEDIA_DIR
        video = directory / "uploads" / f"{SLUG}.mp4"
        audio = directory / "audio" / f"{SLUG}.wav"
        thumbnails = [directory / "frames" / f"{SLUG}-{color}.jpg" for color, _ in COLORS]
        with TemporaryDirectory(dir=directory) as temporary:
            preview = Path(temporary)
            ff.run([
                ff.FFMPEG, "-nostdin", "-v", "error",
                "-f", "lavfi", "-i", "color=c=red:s=640x360:r=25:d=4",
                "-f", "lavfi", "-i", "color=c=blue:s=640x360:r=25:d=4",
                "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                str(preview / video.name),
            ], timeout=15)
            ff.run([ff.FFMPEG, "-nostdin", "-v", "error", "-f", "lavfi",
                    "-i", "sine=frequency=440:sample_rate=44100:duration=3",
                    "-af", "volume=0.1", str(preview / audio.name)], timeout=15)
            for i, thumbnail in enumerate(thumbnails):
                ff.extract_frame(str(preview / video.name), i * 4 + 1, str(preview / thumbnail.name))
            for output in [video, audio, *thumbnails]:
                (preview / output.name).replace(output)

        library = conn.execute(
            "INSERT INTO show(title,category,meta_json) VALUES(?,'personal',?)",
            ("Recut 自制示例", json.dumps({"synopsis": "两段合成画面和一条合成提示音。"})),
        ).lastrowid
        source = conn.execute(
            "INSERT INTO episode(show_id,episode_no,video_path,duration_sec,tag_status) VALUES(?,1,?,8,'done')",
            (library, str(video)),
        ).lastrowid
        shots = [conn.execute(
            "INSERT INTO shot(episode_id,start_sec,end_sec,description,thumb_path) VALUES(?,?,?,?,?)",
            (source, i * 4, (i + 1) * 4, label, str(thumbnail))
        ).lastrowid for i, ((_, label), thumbnail) in enumerate(zip(COLORS, thumbnails))]
        project = conn.execute(
            "INSERT INTO project(name,show_id,template_id,creative_angle,script_md) VALUES(?,?,'drama_recap',?,?)",
            ("示例 · 两个镜头换顺序", library, "把后面的蓝色镜头放到红色之前", SCRIPT),
        ).lastrowid
        conn.execute(
            """INSERT INTO script_seg(project_id,seq,section,text,cue_text,picked_shot_ids,
                       audio_path,audio_duration,voice) VALUES(?,0,'body',?,?,?, ?,3,'demo_tone')""",
            (project, "蓝色在前，红色在后。", "蓝色画面", json.dumps(shots[::-1]), str(audio)),
        )
        conn.execute("INSERT INTO demo_project(slug,project_id) VALUES(?,?)", (SLUG, project))
        return project
