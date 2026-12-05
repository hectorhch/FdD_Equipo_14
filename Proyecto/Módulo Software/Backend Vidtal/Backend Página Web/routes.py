
import base64
import csv
import io
import ipaddress
import math
import re
from datetime import datetime, timezone
from urllib.parse import urlparse
from uuid import uuid4

from flask import Blueprint, Response, jsonify, request

from .database import utc_now

IDENTIFIER = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")


def _identifier(value, label):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError(f"{label} debe contener 1-80 letras, números, guiones, puntos, dos puntos o guion bajo")
    return value


def _object():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("Se requiere un objeto JSON válido")
    return data


def _number(value, name, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} debe ser un número finito")
    if integer and (not isinstance(value, int) or value < 3 or value > 100000):
        raise ValueError("interruptions debe ser un entero entre 3 y 100000")
    if not integer and (value <= 0 or value > 1000000):
        raise ValueError(f"{name} debe ser mayor que cero y menor o igual a 1000000")
    return value


def _timestamp(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("timestamp debe ser ISO 8601 con zona horaria")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError
    except ValueError as exc:
        raise ValueError("timestamp debe ser ISO 8601 con zona horaria") from exc
    return parsed.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _normalize_event(data):
    synced = data.get("synced_from_sd", False)
    if not isinstance(synced, bool):
        raise ValueError("synced_from_sd debe ser booleano")
    if data.get("alert_level", "ALERTA_MAXIMA") != "ALERTA_MAXIMA":
        raise ValueError("Esta versión solo registra ALERTA_MAXIMA")
    return {"event_id": _identifier(data.get("event_id", str(uuid4())), "event_id"),
            "device_id": _identifier(data.get("device_id"), "device_id"),
            "timestamp": _timestamp(data.get("timestamp")), "received_at": utc_now(),
            "interruptions": _number(data.get("interruptions"), "interruptions", integer=True),
            "duration_ms": _number(data.get("duration_ms"), "duration_ms"),
            "frequency_hz": _number(data.get("frequency_hz"), "frequency_hz"),
            "alert_level": "ALERTA_MAXIMA", "synced_from_sd": synced}


def _subscription(data):
    endpoint = data.get("endpoint")
    keys = data.get("keys")
    if not isinstance(endpoint, str) or len(endpoint) > 4096 or not isinstance(keys, dict):
        raise ValueError("Suscripción push incompleta")
    url = urlparse(endpoint)
    if url.scheme != "https" or not url.hostname or url.username or url.password or url.hostname.lower() == "localhost":
        raise ValueError("El endpoint push debe ser una URL HTTPS pública")
    try:
        address = ipaddress.ip_address(url.hostname)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        raise ValueError("El endpoint push debe ser público")
    for key, expected_length in (("p256dh", 65), ("auth", 16)):
        value = keys.get(key)
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", value):
            raise ValueError(f"Clave push {key} inválida")
        try:
            decoded = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        except Exception as exc:
            raise ValueError(f"Clave push {key} inválida") from exc
        if len(decoded) != expected_length:
            raise ValueError(f"Longitud incorrecta de la clave push {key}")
    return {"endpoint": endpoint, "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]}}


def create_routes(db, socketio, push_service, offline_after):
    api = Blueprint("api", __name__, url_prefix="/api")

    @api.errorhandler(ValueError)
    def bad_request(error):
        return jsonify({"error": str(error)}), 400

    def record(data):
        event = _normalize_event(data)
        try:
            detection, created = db.insert_detection(event)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 409
        if created:
            socketio.emit("nueva_alerta", detection)
            socketio.start_background_task(push_service.notify, detection)
        return jsonify({"event_id": detection["event_id"], "created": created, "alert": detection}), 201 if created else 200

    @api.get("/status")
    def status():
        device_id = request.args.get("device_id")
        if device_id:
            _identifier(device_id, "device_id")
        return jsonify(db.status(offline_after, device_id))

    @api.get("/alerts")
    def alerts():
        device_id = request.args.get("device_id")
        if device_id:
            _identifier(device_id, "device_id")
        limit = request.args.get("limit")
        if limit is not None:
            try:
                limit = int(limit)
            except ValueError as exc:
                raise ValueError("limit debe ser un entero entre 1 y 1000") from exc
            if not 1 <= limit <= 1000:
                raise ValueError("limit debe ser un entero entre 1 y 1000")
        return jsonify({"alerts": db.list_detections(limit, device_id)})

    @api.post("/sensor/event")
    def sensor_event():
        return record(_object())

    @api.post("/device/heartbeat")
    def heartbeat():
        device_id = _identifier(_object().get("device_id"), "device_id")
        last_heartbeat = db.heartbeat(device_id)
        state = db.status(offline_after, device_id)
        socketio.emit("estado_dispositivo", state)
        return jsonify({"device_id": device_id, "last_heartbeat": last_heartbeat, "device_status": "ONLINE"})

    @api.post("/simulate")
    def simulate():
        data = _object()
        kind = data.get("tipo", data.get("type"))
        if kind == "bloqueo_lento":
            return jsonify({"accepted": False, "reason": "bloqueo_lento", "alert_level": "NORMAL"})
        if kind != "aleteo_continuo":
            raise ValueError("tipo debe ser aleteo_continuo o bloqueo_lento")
        return record({"device_id": data.get("device_id", "SIMULADOR-WEB"), "timestamp": utc_now(),
                       "interruptions": 3, "duration_ms": 280.0, "frequency_hz": 8.33,
                       "synced_from_sd": False})

    @api.post("/alerts/<int:alert_id>/acknowledge")
    def acknowledge(alert_id):
        detection = db.acknowledge(alert_id)
        if detection is None:
            return jsonify({"error": "Alerta no encontrada"}), 404
        state = db.status(offline_after)
        socketio.emit("alerta_atendida", {"alert": detection, "status": state})
        return jsonify({"alert": detection, "status": state})

    @api.get("/push/public-key")
    def public_key():
        return jsonify({"publicKey": push_service.public_key})

    @api.post("/push/subscribe")
    def subscribe():
        db.save_subscription(_subscription(_object()))
        return jsonify({"subscribed": True}), 201

    @api.get("/export/csv")
    def export_csv():
        fields = ("id", "event_id", "device_id", "timestamp", "received_at", "interruptions", "duration_ms",
                  "frequency_hz", "alert_level", "acknowledged", "synced_from_sd")
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows(db.list_detections())
        return Response(output.getvalue().encode("utf-8-sig"), mimetype="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="vidtal_detecciones.csv"'})

    return api
