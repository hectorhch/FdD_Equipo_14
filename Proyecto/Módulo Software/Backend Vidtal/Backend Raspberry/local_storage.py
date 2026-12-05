
import csv
import os
import sqlite3
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

FIELDS = ("event_id", "device_id", "timestamp", "interruptions", "duration_ms", "frequency_hz", "alert_level", "synced")


class LocalStorage:
    def __init__(self, db_path, csv_path):
        self.db_path, self.csv_path = Path(db_path), Path(csv_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        with self._connect() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS events (
                event_id TEXT PRIMARY KEY, device_id TEXT NOT NULL, timestamp TEXT NOT NULL,
                interruptions INTEGER NOT NULL, duration_ms REAL NOT NULL, frequency_hz REAL NOT NULL,
                alert_level TEXT NOT NULL, synced INTEGER NOT NULL DEFAULT 0,
                csv_written INTEGER NOT NULL DEFAULT 0
            )""")

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA synchronous=FULL")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def save(self, event):
        with self._lock, self._connect() as conn:
            conn.execute("""INSERT OR IGNORE INTO events
                (event_id, device_id, timestamp, interruptions, duration_ms, frequency_hz, alert_level)
                VALUES (:event_id, :device_id, :timestamp, :interruptions, :duration_ms, :frequency_hz, :alert_level)""", event)
        self.refresh_csv()

    def refresh_csv(self):
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute("SELECT " + ", ".join(FIELDS) + " FROM events ORDER BY rowid").fetchall()
            tmp_path = None
            try:
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=self.csv_path.parent,
                                                 prefix=".vidtal-", suffix=".tmp", delete=False) as tmp:
                    tmp_path = tmp.name
                    writer = csv.DictWriter(tmp, fieldnames=FIELDS)
                    writer.writeheader()
                    writer.writerows(dict(row) for row in rows)
                    tmp.flush()
                    os.fsync(tmp.fileno())
                os.replace(tmp_path, self.csv_path)
                tmp_path = None
                with self._connect() as conn:
                    conn.execute("UPDATE events SET csv_written=1 WHERE csv_written=0")
            finally:
                if tmp_path and os.path.exists(tmp_path):
                    os.unlink(tmp_path)

    def pending(self, limit=100):
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT " + ", ".join(FIELDS) +
                                " FROM events WHERE synced=0 AND csv_written=1 ORDER BY rowid LIMIT ?", (limit,)).fetchall()
            return [dict(row) for row in rows]

    def ensure_csv(self):
        with self._lock, self._connect() as conn:
            dirty = conn.execute("SELECT 1 FROM events WHERE csv_written=0 LIMIT 1").fetchone()
            if dirty or not self.csv_path.exists():
                self.refresh_csv()

    def mark_synced(self, event_id):
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE events SET synced=1, csv_written=0 WHERE event_id=?", (event_id,))
        self.refresh_csv()
