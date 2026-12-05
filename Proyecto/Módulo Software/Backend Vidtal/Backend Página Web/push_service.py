
import base64
import json
import logging
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pywebpush import WebPushException, webpush

logger = logging.getLogger(__name__)


def ensure_vapid_key(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        private = ec.generate_private_key(ec.SECP256R1())
        data = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption())
        try:
            fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
    private = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(private, ec.EllipticCurvePrivateKey) or not isinstance(private.curve, ec.SECP256R1):
        raise ValueError("La clave VAPID existente no es una clave EC P-256 válida")
    raw_public = private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw_public).rstrip(b"=").decode("ascii")


class PushService:
    def __init__(self, db, private_key_path, subject):
        self.db, self.private_key_path, self.subject = db, str(private_key_path), subject
        self.public_key = ensure_vapid_key(private_key_path)

    def notify(self, detection):
        payload = json.dumps({"title": "VIDTAL · Alerta máxima",
                              "body": "Posible polilla detectada por " + detection["device_id"] + ". Revisa el panel.",
                              "alert_id": detection["id"], "url": "/"}, ensure_ascii=False)
        for subscription in self.db.subscriptions():
            try:
                webpush(subscription_info=subscription, data=payload,
                        vapid_private_key=self.private_key_path, vapid_claims={"sub": self.subject},
                        ttl=300, timeout=5)
            except WebPushException as exc:
                if exc.response is not None and exc.response.status_code in (404, 410):
                    self.db.delete_subscription(subscription["endpoint"])
                    logger.info("Se eliminó una suscripción push vencida")
                else:
                    logger.warning("No se pudo entregar una notificación push: %s", exc)
            except Exception as exc:
                logger.warning("Error al enviar Web Push: %s", exc)
