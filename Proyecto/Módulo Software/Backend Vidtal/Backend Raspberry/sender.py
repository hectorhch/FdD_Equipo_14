
import logging
import sqlite3
import threading
import time

import requests

logger = logging.getLogger(__name__)


class Sender:
    def __init__(self, storage, server_url, device_id, heartbeat_seconds=30, retry_seconds=5,
                 timeout=5, verify=True):
        self.storage, self.server_url, self.device_id = storage, server_url.rstrip("/"), device_id
        self.heartbeat_seconds, self.retry_seconds, self.timeout, self.verify = heartbeat_seconds, retry_seconds, timeout, verify
        self._stop = threading.Event()
        self._thread = None
        self._session = requests.Session()

    def start(self):
        self._thread = threading.Thread(target=self._run, name="vidtal-sender", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=self.timeout + 2)
        self._session.close()

    def _post(self, path, data):
        response = self._session.post(self.server_url + path, json=data, timeout=self.timeout, verify=self.verify)
        response.raise_for_status()
        return response.json()

    def _run(self):
        next_heartbeat = 0.0
        while not self._stop.is_set():
            if time.monotonic() >= next_heartbeat:
                try:
                    self._post("/api/device/heartbeat", {"device_id": self.device_id})
                    logger.info("Latido enviado")
                except (requests.RequestException, ValueError) as exc:
                    logger.warning("Sin conexión para latido: %s", exc)
                next_heartbeat = time.monotonic() + self.heartbeat_seconds
            try:
                self.storage.ensure_csv()
                for event in self.storage.pending():
                    if self._stop.is_set() or time.monotonic() >= next_heartbeat:
                        break
                    payload = {key: event[key] for key in ("event_id", "device_id", "timestamp", "interruptions", "duration_ms", "frequency_hz", "alert_level")}
                    payload["synced_from_sd"] = True
                    try:
                        reply = self._post("/api/sensor/event", payload)
                        if reply.get("event_id") != event["event_id"]:
                            raise ValueError("El servidor no confirmó el ID del evento")
                        self.storage.mark_synced(event["event_id"])
                        logger.info("Evento %s sincronizado", event["event_id"])
                    except (requests.RequestException, ValueError) as exc:
                        logger.warning("Evento pendiente de reintento: %s", exc)
                        break
            except (OSError, sqlite3.Error) as exc:
                logger.error("No se pudo preparar el respaldo local: %s", exc)
            self._stop.wait(self.retry_seconds)
