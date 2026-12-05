# VIDTAL · Backend

Este proyecto contiene el servidor que recibe las detecciones de VIDTAL y el programa que se ejecutará en la Raspberry Pi. **La interfaz web no está incluida**: tu compañero puede crearla y conectarla a la API.


## 1. Instalar y encender el servidor

Necesitas Python 3.10 o superior. Abre una terminal en la carpeta del proyecto.

**En Windows, con PowerShell:**

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m backend.app
```

**En Linux o macOS:**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m backend.app
```

Abre [http://127.0.0.1:5000](http://127.0.0.1:5000): verás un mensaje JSON que confirma que el backend está activo. Puedes consultar [http://127.0.0.1:5000/api/status](http://127.0.0.1:5000/api/status) para ver el estado del dispositivo y las alertas.

## 2. Probar una alerta sin Raspberry

Deja el servidor encendido y abre **otra terminal**. En PowerShell ejecuta:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:5000/api/simulate -ContentType 'application/json' -Body '{"tipo":"aleteo_continuo"}'
```

En Linux o macOS:

```bash
curl -X POST http://127.0.0.1:5000/api/simulate -H 'Content-Type: application/json' -d '{"tipo":"aleteo_continuo"}'
```

Después abre [http://127.0.0.1:5000/api/alerts](http://127.0.0.1:5000/api/alerts) para ver la detección. También puedes enviar `"bloqueo_lento"`: el servidor lo descarta sin crear una alerta.


## 3. Para el sensor y la Raspberry

Lee [docs/RASPBERRY.md](docs/RASPBERRY.md). Explica cómo ejecutar el simulador, conectar el sensor y configurar la dirección del servidor. La barrera detecta patrones de aleteo; no confirma por sí sola la especie del insecto.


## Antes de usarlo fuera de una red de prueba

El servidor usa el modo de desarrollo de Flask, permite CORS desde cualquier origen y todavía no tiene autenticación. Antes de exponerlo a internet se necesitan HTTPS confiable, autenticación, controles de acceso y un despliegue apropiado. La guía de la API explica cómo preparar Web Push.
