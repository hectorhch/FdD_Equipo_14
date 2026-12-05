
import argparse
import os
from pathlib import Path

from flask import Flask, jsonify
from flask_cors import CORS
from flask_socketio import SocketIO

from .database import Database
from .push_service import PushService
from .routes import create_routes

BASE_DIR = Path(__file__).resolve().parent


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True, static_folder=None)
    app.config.update(
        DATABASE_PATH=os.getenv("VIDTAL_SERVER_DB", str(BASE_DIR / "instance" / "vidtal_server.db")),
        VAPID_PRIVATE_KEY_PATH=os.getenv("VIDTAL_VAPID_KEY", str(BASE_DIR / "instance" / "vapid_private.pem")),
        VAPID_SUBJECT=os.getenv("VIDTAL_VAPID_SUBJECT", "mailto:admin@example.com"),
        OFFLINE_AFTER_SECONDS=int(os.getenv("VIDTAL_OFFLINE_AFTER_SECONDS", "90")),
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    if config:
        app.config.update(config)
    db = Database(app.config["DATABASE_PATH"])
    push_service = PushService(db, app.config["VAPID_PRIVATE_KEY_PATH"], app.config["VAPID_SUBJECT"])
    CORS(app, resources={r"/api/*": {"origins": "*"}})
    socketio = SocketIO(app, async_mode="threading", cors_allowed_origins="*")
    app.extensions["vidtal_db"] = db
    app.extensions["vidtal_push"] = push_service
    app.extensions["vidtal_socketio"] = socketio
    app.register_blueprint(create_routes(db, socketio, push_service, app.config["OFFLINE_AFTER_SECONDS"]))

    @app.get("/")
    def index():
        return jsonify({"proyecto": "VIDTAL", "servicio": "backend", "estado": "activo", "estado_dispositivo": "/api/status"})

    return app


def main():
    parser = argparse.ArgumentParser(description="Servidor central VIDTAL")
    parser.add_argument("--host", default="0.0.0.0", help="Interfaz de escucha; por defecto todas")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--cert", help="Certificado HTTPS en formato PEM")
    parser.add_argument("--key", help="Clave privada del certificado HTTPS")
    args = parser.parse_args()
    if bool(args.cert) != bool(args.key):
        parser.error("--cert y --key deben proporcionarse juntos")
    app = create_app()
    options = {"ssl_context": (args.cert, args.key)} if args.cert else {}
    app.extensions["vidtal_socketio"].run(app, host=args.host, port=args.port, debug=False,
                                          use_reloader=False, allow_unsafe_werkzeug=True, **options)


if __name__ == "__main__":
    main()
