
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Database:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS detections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    device_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    interruptions INTEGER NOT NULL,
                    duration_ms REAL NOT NULL,
                    frequency_hz REAL NOT NULL,
                    alert_level TEXT NOT NULL,
                    acknowledged INTEGER NOT NULL DEFAULT 0,
                    synced_from_sd INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_detections_ack ON detections(acknowledged, device_id);
                CREATE TABLE IF NOT EXISTS devices (
                    device_id TEXT PRIMARY KEY,
                    last_heartbeat TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS push_subscriptions (
                    endpoint TEXT PRIMARY KEY,
                    subscription_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
            """)

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA synchronous=FULL")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    @staticmethod
    def _detection(row):
        if row is None:
            return None
        item = dict(row)
        item["acknowledged"] = bool(item["acknowledged"])
        item["synced_from_sd"] = bool(item["synced_from_sd"])
        return item

    def insert_detection(self, event):
        with self.connect() as conn:
            cursor = conn.execute("""INSERT OR IGNORE INTO detections
                (event_id, device_id, timestamp, received_at, interruptions, duration_ms,
                 frequency_hz, alert_level, synced_from_sd)
                VALUES (:event_id, :device_id, :timestamp, :received_at, :interruptions, :duration_ms,
                        :frequency_hz, :alert_level, :synced_from_sd)""", event)
            row = self._detection(conn.execute("SELECT * FROM detections WHERE event_id=?", (event["event_id"],)).fetchone())
            created = cursor.rowcount == 1
            if not created and any(row[key] != event[key] for key in
                                   ("device_id", "timestamp", "interruptions", "duration_ms", "frequency_hz", "alert_level", "synced_from_sd")):
                raise ValueError("El event_id ya pertenece a un evento diferente")
            return row, created

    def list_detections(self, limit=None, device_id=None):
        query, params = "SELECT * FROM detections", []
        if device_id:
            query += " WHERE device_id=?"
            params.append(device_id)
        query += " ORDER BY id DESC"
        if limit is not None:
            query += " LIMIT ?"
            params.append(limit)
        with self.connect() as conn:
            return [self._detection(row) for row in conn.execute(query, params).fetchall()]

    def acknowledge(self, alert_id):
        with self.connect() as conn:
            cursor = conn.execute("UPDATE detections SET acknowledged=1 WHERE id=?", (alert_id,))
            if not cursor.rowcount:
                return None
            return self._detection(conn.execute("SELECT * FROM detections WHERE id=?", (alert_id,)).fetchone())

    def heartbeat(self, device_id):
        now = utc_now()
        with self.connect() as conn:
            conn.execute("""INSERT INTO devices(device_id, last_heartbeat) VALUES (?, ?)
                ON CONFLICT(device_id) DO UPDATE SET last_heartbeat=excluded.last_heartbeat""", (device_id, now))
        return now

    def status(self, offline_after, device_id=None):
        now = datetime.now(timezone.utc)
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM devices ORDER BY last_heartbeat DESC").fetchall()
            if device_id:
                total = conn.execute("SELECT COUNT(*) FROM detections WHERE device_id=?", (device_id,)).fetchone()[0]
                active = conn.execute("SELECT COUNT(*) FROM detections WHERE device_id=? AND acknowledged=0", (device_id,)).fetchone()[0]
            else:
                total = conn.execute("SELECT COUNT(*) FROM detections").fetchone()[0]
                active = conn.execute("SELECT COUNT(*) FROM detections WHERE acknowledged=0").fetchone()[0]
        devices = []
        for row in rows:
            last = datetime.fromisoformat(row["last_heartbeat"].replace("Z", "+00:00"))
            devices.append({"device_id": row["device_id"], "last_heartbeat": row["last_heartbeat"],
                            "status": "ONLINE" if (now - last).total_seconds() <= offline_after else "OFFLINE"})
        selected = next((d for d in devices if d["device_id"] == device_id), None) if device_id else (devices[0] if devices else None)
        return {"device_id": device_id or (selected["device_id"] if selected else None),
                "device_status": selected["status"] if selected else "OFFLINE",
                "last_heartbeat": selected["last_heartbeat"] if selected else None,
                "alert_level": "ALERTA_MAXIMA" if active else "NORMAL",
                "total_detections": total, "unacknowledged": active, "devices": devices}

    def save_subscription(self, subscription):
        with self.connect() as conn:
            conn.execute("""INSERT INTO push_subscriptions(endpoint, subscription_json, created_at) VALUES (?, ?, ?)
                ON CONFLICT(endpoint) DO UPDATE SET subscription_json=excluded.subscription_json, created_at=excluded.created_at""",
                (subscription["endpoint"], json.dumps(subscription), utc_now()))

    def subscriptions(self):
        with self.connect() as conn:
            return [json.loads(row[0]) for row in conn.execute("SELECT subscription_json FROM push_subscriptions").fetchall()]

    def delete_subscription(self, endpoint):
        with self.connect() as conn:
            conn.execute("DELETE FROM push_subscriptions WHERE endpoint=?", (endpoint,))
