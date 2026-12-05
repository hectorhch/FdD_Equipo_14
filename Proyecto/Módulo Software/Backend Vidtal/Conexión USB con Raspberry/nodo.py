import argparse
import json
import os
import selectors
import struct
import sqlite3
import time
from contextlib import ExitStack
from pathlib import Path
from raspberry_node.ir_detector import FlutterDetector, simulate_flutter, simulate_slow_block

EQUIPO = "VIDTAL-NODO-01"


def emitir(tipo, datos):
    mensaje = json.dumps([tipo, datos], separators=(",", ":"))
    print("VTUSB " + mensaje, flush=True)


SOLICITAR_EVENTOS = 0xC030B404
LEER_NIVEL = 0xC040B408
GPIOHANDLE_REQUEST_INPUT = 1 << 0
GPIOHANDLE_REQUEST_BIAS_PULL_UP = 1 << 5
AMBOS_FLANCOS = 3


def conectar(pin, recursos):
    import fcntl

    modo = GPIOHANDLE_REQUEST_INPUT | GPIOHANDLE_REQUEST_BIAS_PULL_UP
    peticion = bytearray(struct.pack("=III32si", pin, modo, AMBOS_FLANCOS, b"VidTal", -1))
    with open("/dev/gpiochip0", "rb", buffering=0) as chip:
        try:
            fcntl.ioctl(chip, SOLICITAR_EVENTOS, peticion)
        except OSError as error:
            raise SystemExit(f"GPIO{pin}: fallo al solicitar entrada con pull-up interno. {error}") from error
    descriptor = struct.unpack_from("=i", peticion, 44)[0]
    recursos.callback(os.close, descriptor)
    nivel = bytearray(64)
    fcntl.ioctl(descriptor, LEER_NIVEL, nivel)
    return descriptor, bool(nivel[0])


class Pantalla:

    def __init__(self):
        self.visible = {}
        self.proximo = {}
        self.pendiente = {}

    def cambiar(self, pin, bloqueado):
        self.pendiente[pin] = bloqueado

    def actualizar(self, ahora):
        espera = 1.0
        for pin, bloqueado in list(self.pendiente.items()):
            if self.visible.get(pin) == bloqueado:
                del self.pendiente[pin]
                continue
            restante = self.proximo.get(pin, 0) - ahora
            if restante > 0:
                espera = min(espera, restante)
                continue
            emitir("estado", [pin, "BLOQUEADO" if bloqueado else "LIBRE"])
            self.visible[pin] = bloqueado
            self.proximo[pin] = ahora + 0.05
            del self.pendiente[pin]
        return espera


def guardar(db, pin, evento):
    evento["event_id"] = f"GPIO{pin}-" + evento["event_id"]
    evento["device_id"] = EQUIPO
    evento["synced_from_sd"] = True
    with db:
        db.execute("INSERT INTO eventos VALUES (?)", (json.dumps(evento),))
    emitir("evento", evento)


def ejecutar(pines, prueba):
    if prueba:
        detectados = []
        detector = FlutterDetector(detectados.append)
        simulate_slow_block(detector)
        assert not detectados
        simulate_flutter(detector)
        assert len(detectados) == 1
        emitir("prueba", "Detector correcto. Prueba sin GPIO ni alertas reales.")
        return
    with ExitStack() as recursos:
        db = sqlite3.connect(Path(__file__).with_name("eventos.sqlite"))
        recursos.callback(db.close)
        db.execute("CREATE TABLE IF NOT EXISTS eventos (datos TEXT NOT NULL)")
        entradas = recursos.enter_context(selectors.DefaultSelector())
        detectores = {}
        pantalla = Pantalla()
        for pin in pines:
            detectores[pin] = FlutterDetector(lambda e, p=pin: guardar(db, p, e))
            descriptor, bloqueado = conectar(pin, recursos)
            entradas.register(descriptor, selectors.EVENT_READ, pin)
            pantalla.cambiar(pin, bloqueado)
        pantalla.actualizar(time.monotonic())
        print("Lectura activa. Entrada con pull-up interno solicitado. Ctrl+C para terminar.", flush=True)
        for datos, in db.execute("SELECT datos FROM eventos ORDER BY rowid"):
            emitir("evento", json.loads(datos))
        siguiente = 0
        while True:
            if time.monotonic() >= siguiente:
                emitir("latido", EQUIPO)
                siguiente = time.monotonic() + 10
            espera = pantalla.actualizar(time.monotonic())
            for clave, _ in entradas.select(timeout=espera):
                pin = clave.data
                nanos, flanco = struct.unpack_from("=QI", os.read(clave.fd, 16))
                instante = nanos / 1_000_000_000
                detector = detectores[pin]
                bloqueado = flanco == 1
                pantalla.cambiar(pin, bloqueado)
                pantalla.actualizar(time.monotonic())
                if bloqueado:
                    detector.beam_blocked(instante)
                else:
                    detector.beam_restored(instante)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pin", type=int, choices=[12, 17])
    parser.add_argument("--prueba", action="store_true")
    args = parser.parse_args()
    try:
        ejecutar([args.pin] if args.pin else [12, 17], args.prueba)
    except KeyboardInterrupt:
        print("Lectura detenida.")
    except OSError as error:
        raise SystemExit(f"Revisa gpiochip0, permisos y programas que usan GPIO12/17. {error}")
