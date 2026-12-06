#!/usr/bin/env bash
# BloodTek - arranque en Linux/macOS (equivalente a INICIAR.bat / COMPROBAR.bat)
#   ./iniciar.sh              -> arranca el servidor y el dashboard
#   ./iniciar.sh --comprobar  -> pruebas automaticas + lectura de los dos canales
#   ./iniciar.sh --usb        -> puente USB: guarda en datos/ lo que envia el Uno por el cable (JSON) y,
#                                si .env tiene THINGSPEAK_KEY, lo sube al canal 1 (ACTUALIZADO 5-dic: puente/)
#   ./iniciar.sh --usb --stdin -> el mismo puente leyendo lineas del teclado (pruebas sin Arduino)
set -e
cd "$(dirname "$0")"
PY_SISTEMA="$(command -v python3 || true)"          # antes de activar el .venv (para el puente USB)

if [ -f .venv/bin/activate ]; then
    # shellcheck disable=SC1091
    source .venv/bin/activate
fi
PY="$(command -v python || command -v python3)"

if [ ! -f config.local.json ]; then
    echo "[AVISO] Falta config.local.json: se usara config.example.json (canales sin configurar)."
fi

if [ "${1:-}" = "--usb" ]; then
    shift
    PYUSB=""                                       # el puente necesita pyserial, requests y python-dotenv
    for candidato in "$PY" "$PY_SISTEMA"; do
        if [ -n "$candidato" ] && "$candidato" -c "import serial, requests, dotenv" 2>/dev/null; then PYUSB="$candidato"; break; fi
    done
    if [ -z "$PYUSB" ]; then
        echo "[ERROR] Faltan dependencias del puente. Instalalas con:  python -m pip install -r requirements.txt"; exit 1
    fi
    exec "$PYUSB" puente/puente_usb_thingspeak.py "$@"
fi

if [ "${1:-}" = "--comprobar" ]; then
    "$PY" -m unittest discover -s tests -v
    "$PY" herramientas/comprobar_canales.py
    exit 0
fi

echo "BLOODTEK - ThingSpeak  ->  abre http://127.0.0.1:8000  (Ctrl+C para detener)"
exec "$PY" inicio.py
