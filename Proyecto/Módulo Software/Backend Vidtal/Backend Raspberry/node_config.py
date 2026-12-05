
import os
from pathlib import Path

NODE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("VIDTAL_NODE_DATA_DIR", str(NODE_DIR / "data"))).expanduser()
SERVER_URL = os.getenv("VIDTAL_SERVER_URL", "http://127.0.0.1:5000").rstrip("/")
DEVICE_ID = os.getenv("VIDTAL_DEVICE_ID", "VIDTAL-NODO-01")
GPIO_PIN = int(os.getenv("VIDTAL_GPIO_PIN", "17"))
IR_ACTIVE_LOW = os.getenv("VIDTAL_IR_ACTIVE_LOW", "1").lower() in ("1", "true", "yes", "si")

MIN_INTERRUPTS = int(os.getenv("VIDTAL_MIN_INTERRUPTS", "3"))
WINDOW_MS = float(os.getenv("VIDTAL_WINDOW_MS", "800"))
MAX_BLOCK_MS = float(os.getenv("VIDTAL_MAX_BLOCK_MS", "400"))
HEARTBEAT_SECONDS = float(os.getenv("VIDTAL_HEARTBEAT_SECONDS", "30"))
RETRY_SECONDS = float(os.getenv("VIDTAL_RETRY_SECONDS", "5"))
REQUEST_TIMEOUT_SECONDS = float(os.getenv("VIDTAL_REQUEST_TIMEOUT_SECONDS", "5"))
CA_BUNDLE = os.getenv("VIDTAL_CA_BUNDLE") or True

CSV_PATH = DATA_DIR / "microsd_detecciones.csv"
DATABASE_PATH = DATA_DIR / "detecciones_local.db"
