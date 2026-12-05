import argparse
import json
import os
import time
from pathlib import Path
from urllib.request import Request, urlopen

API = "http://127.0.0.1:5000/api"


def enviar(ruta, datos):
    peticion = Request(API + ruta, json.dumps(datos).encode(),
                       {"Content-Type": "application/json"})
    with urlopen(peticion, timeout=4) as respuesta:
        return json.load(respuesta)


def procesar(linea, nueva):
    if b"VTUSB " not in linea:
        return
    try:
        tipo, datos = json.loads(linea.split(b"VTUSB ", 1)[1])
    except (ValueError, TypeError):
        return
    if tipo == "evento":
        if not isinstance(datos, dict) or not datos.get("event_id"):
            return
        respuesta = enviar("/sensor/event", datos)
        if respuesta.get("event_id") != datos["event_id"]:
            raise ValueError("El servidor no confirmó el evento")
        if respuesta.get("created"):
            print("ALERTA GUARDADA", datos["event_id"], datos["frequency_hz"], "Hz", flush=True)
    elif nueva and tipo == "latido":
        respuesta = enviar("/device/heartbeat", {"device_id": datos})
        print("USB conectado:", respuesta["device_status"], flush=True)
    elif nueva and tipo in ("estado", "prueba"):
        print(datos, flush=True)
    if nueva and tipo in ("latido", "estado"):
        return tipo, datos


def publicar(ruta, estado):
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(json.dumps(estado), encoding="utf-8")
    temporal.replace(ruta)


def seguir(ruta):
    destino = os.environ.get("VIDTAL_PANEL_ESTADO")
    estado = {"ultimo": 0, "sensores": {}}
    pendiente = bool(destino)
    print("Esperando el registro de PuTTY en", ruta, flush=True)
    while not ruta.exists():
        time.sleep(1)
    inicio = ruta.stat().st_size
    posicion = 0
    while True:
        try:
            with ruta.open("rb") as entrada:
                if ruta.stat().st_size < posicion:
                    posicion = inicio = 0
                    estado = {"ultimo": 0, "sensores": {}}
                    pendiente = bool(destino)
                entrada.seek(posicion)
                while True:
                    linea = entrada.readline()
                    if not linea.endswith(b"\n"):
                        break
                    mensaje = procesar(linea, posicion >= inicio)
                    if destino and mensaje:
                        tipo, datos = mensaje
                        ahora = time.time()
                        if ahora - estado["ultimo"] > 30:
                            estado["sensores"].clear()
                        estado["ultimo"] = ahora
                        if (tipo == "estado" and isinstance(datos, list) and len(datos) == 2
                                and datos[0] in (12, 17) and datos[1] in ("LIBRE", "BLOQUEADO")):
                            estado["sensores"][datos[0]] = {"nivel": datos[1], "hora": ahora}
                        pendiente = True
                    posicion = entrada.tell()
            if pendiente:
                publicar(Path(destino), estado)
                pendiente = False
            time.sleep(0.1)
        except (OSError, ValueError, KeyError) as error:
            print("Revisa el registro y el servidor local. Reintento en 4 s:", error, flush=True)
            time.sleep(4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archivo", nargs="?", type=Path, default=Path.home() / "vidtal-usb.log")
    try:
        seguir(parser.parse_args().archivo)
    except KeyboardInterrupt:
        print("Puente detenido.")
