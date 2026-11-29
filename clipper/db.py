"""Tiny SQLite memory so the agent never processes or uploads the same thing twice."""
import datetime
import sqlite3
from pathlib import Path


class DB:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS videos(
                id TEXT PRIMARY KEY, title TEXT, status TEXT, updated TEXT);
            CREATE TABLE IF NOT EXISTS clips(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                video_id TEXT, path TEXT, title TEXT, description TEXT,
                start REAL, end REAL, score REAL,
                youtube_id TEXT, uploaded_at TEXT, error TEXT);
            """
        )
        self.conn.commit()

    @staticmethod
    def _now():
        return datetime.datetime.now(datetime.timezone.utc).isoformat()

    def seen(self, video_id: str) -> bool:
        row = self.conn.execute("SELECT 1 FROM videos WHERE id=?", (video_id,)).fetchone()
        return row is not None

    def set_video(self, video_id, title, status):
        self.conn.execute(
            "INSERT OR REPLACE INTO videos(id,title,status,updated) VALUES(?,?,?,?)",
            (video_id, title, status, self._now()),
        )
        self.conn.commit()

    def add_clip(self, video_id, path, title, description, start, end, score):
        cur = self.conn.execute(
            "INSERT INTO clips(video_id,path,title,description,start,end,score) VALUES(?,?,?,?,?,?,?)",
            (video_id, str(path), title, description, start, end, score),
        )
        self.conn.commit()
        return cur.lastrowid

    def pending_clips(self):
        return self.conn.execute(
            "SELECT * FROM clips WHERE youtube_id IS NULL AND error IS NULL ORDER BY score DESC, id"
        ).fetchall()

    def mark_uploaded(self, clip_id, youtube_id):
        self.conn.execute(
            "UPDATE clips SET youtube_id=?, uploaded_at=? WHERE id=?",
            (youtube_id, self._now(), clip_id),
        )
        self.conn.commit()

    def mark_clip_error(self, clip_id, error):
        self.conn.execute("UPDATE clips SET error=? WHERE id=?", (str(error)[:500], clip_id))
        self.conn.commit()

    def uploads_last_24h(self) -> int:
        since = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=24)).isoformat()
        row = self.conn.execute(
            "SELECT COUNT(*) FROM clips WHERE uploaded_at IS NOT NULL AND uploaded_at >= ?", (since,)
        ).fetchone()
        return row[0]
