
import logging
import threading
import time
from collections import deque
from datetime import datetime, timezone
from uuid import uuid4

logger = logging.getLogger(__name__)


class FlutterDetector:

    def __init__(self, on_detection, min_interrupts=3, window_ms=800, max_block_ms=400):
        if min_interrupts < 2 or window_ms <= 0 or max_block_ms <= 0:
            raise ValueError("Los umbrales del detector deben ser positivos y min_interrupts >= 2")
        self.on_detection = on_detection
        self.min_interrupts = min_interrupts
        self.window_s = window_ms / 1000.0
        self.max_block_s = max_block_ms / 1000.0
        self._lock = threading.Lock()
        self._blocked_at = None
        self._cuts = deque()
        self._last_valid_start = None
        self._alerted = False

    def beam_blocked(self, when=None):
        with self._lock:
            if self._blocked_at is None:
                self._blocked_at = time.monotonic() if when is None else when

    def beam_restored(self, when=None):
        event = None
        end = time.monotonic() if when is None else when
        with self._lock:
            if self._blocked_at is None:
                return None
            start, self._blocked_at = self._blocked_at, None
            block_duration = end - start
            if block_duration < 0 or block_duration > self.max_block_s:
                return None
            if self._last_valid_start is None or start - self._last_valid_start > self.window_s:
                self._cuts.clear()
                self._alerted = False
            self._last_valid_start = start
            self._cuts.append((start, end))
            while self._cuts and start - self._cuts[0][0] > self.window_s:
                self._cuts.popleft()
            if len(self._cuts) >= self.min_interrupts and not self._alerted:
                first_start = self._cuts[0][0]
                elapsed_starts = start - first_start
                if elapsed_starts <= 0:
                    return None
                self._alerted = True
                event = {
                    "event_id": str(uuid4()),
                    "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                    "interruptions": len(self._cuts),
                    "duration_ms": round((end - first_start) * 1000, 2),
                    "frequency_hz": round((len(self._cuts) - 1) / elapsed_starts, 2),
                    "alert_level": "ALERTA_MAXIMA",
                }
        if event:
            self.on_detection(event)
        return event


class GPIOReader:
    """Adapta los flancos físicos del receptor a FlutterDetector."""

    def __init__(self, detector, pin=17, active_low=True):
        try:
            from gpiozero import DigitalInputDevice
        except ImportError as exc:
            raise RuntimeError("Instala gpiozero en la Raspberry Pi o usa --simulate") from exc
        self.detector = detector
        self.device = DigitalInputDevice(pin, pull_up=active_low, bounce_time=None)
        self.device.when_activated = lambda: detector.beam_blocked()
        self.device.when_deactivated = lambda: detector.beam_restored()
        if self.device.is_active:
            detector.beam_blocked()
        logger.info("Barrera IR en GPIO BCM %s, activo %s", pin, "bajo" if active_low else "alto")

    def close(self):
        self.device.close()


def simulate_flutter(detector):
    """Tres cortes reales de 40 ms separados por 80 ms, sin hardware."""
    for _ in range(3):
        detector.beam_blocked()
        time.sleep(0.04)
        detector.beam_restored()
        time.sleep(0.08)


def simulate_slow_block(detector):
    detector.beam_blocked()
    time.sleep(detector.max_block_s + 0.1)
    detector.beam_restored()
