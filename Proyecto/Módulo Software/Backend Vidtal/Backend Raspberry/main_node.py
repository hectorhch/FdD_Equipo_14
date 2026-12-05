
import argparse
import logging
import queue
import sys
import threading
import time

from . import node_config as config
from .ir_detector import FlutterDetector, GPIOReader, simulate_flutter, simulate_slow_block
from .local_storage import LocalStorage
from .sender import Sender

logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Nodo VIDTAL: barrera IR y cola local")
    parser.add_argument("--simulate", action="store_true", help="Usar una barrera simulada en PC")
    parser.add_argument("--auto-interval", type=float, default=0, help="En simulación, generar una ráfaga cada N segundos")
    args = parser.parse_args()
    if args.auto_interval and (not args.simulate or args.auto_interval <= config.WINDOW_MS / 1000):
        parser.error("--auto-interval requiere --simulate y un intervalo superior a la ventana")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    storage = LocalStorage(config.DATABASE_PATH, config.CSV_PATH)
    events = queue.Queue()
    detector = FlutterDetector(events.put, config.MIN_INTERRUPTS, config.WINDOW_MS, config.MAX_BLOCK_MS)
    sender = Sender(storage, config.SERVER_URL, config.DEVICE_ID, config.HEARTBEAT_SECONDS,
                    config.RETRY_SECONDS, config.REQUEST_TIMEOUT_SECONDS, config.CA_BUNDLE)
    stop = threading.Event()

    def save_events():
        while not stop.is_set() or not events.empty():
            try:
                event = events.get(timeout=0.5)
            except queue.Empty:
                continue
            event["device_id"] = config.DEVICE_ID
            while True:
                try:
                    storage.save(event)
                    logger.info("Detección guardada en SQLite y CSV: %s", event["event_id"])
                    break
                except Exception as exc:
                    logger.error("Fallo al guardar localmente; se reintentará: %s", exc)
                    if stop.wait(3):
                        logger.error("Evento no confirmado en disco: %s", event["event_id"])
                        break
            events.task_done()

    saver = threading.Thread(target=save_events, name="vidtal-storage", daemon=True)
    saver.start()
    sender.start()
    reader = None
    try:
        if not args.simulate:
            reader = GPIOReader(detector, config.GPIO_PIN, config.IR_ACTIVE_LOW)
            logger.info("Nodo activo. Ctrl+C para finalizar")
            while True:
                time.sleep(1)
        elif args.auto_interval:
            logger.info("Simulación automática cada %.1f segundos. Ctrl+C para finalizar", args.auto_interval)
            while True:
                simulate_flutter(detector)
                time.sleep(args.auto_interval)
        else:
            print("Simulador: Enter = aleteo, b = bloqueo lento, q = salir", flush=True)
            for line in sys.stdin:
                command = line.strip().lower()
                if command == "q":
                    break
                if command == "b":
                    simulate_slow_block(detector)
                    print("Bloqueo lento descartado", flush=True)
                elif not command:
                    simulate_flutter(detector)
                else:
                    print("Usa Enter, b o q", flush=True)
    except KeyboardInterrupt:
        logger.info("Cerrando nodo")
    finally:
        if reader:
            reader.close()
        stop.set()
        saver.join(timeout=5)
        sender.stop()


if __name__ == "__main__":
    main()
