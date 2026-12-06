@echo off
REM BloodTek: puente USB para Windows (equivale a "./iniciar.sh --usb" en Linux/Mac).
REM ACTUALIZADO 5-dic-2026: el puente esta en puente\ y usa pyserial, requests y python-dotenv.
REM Lee el Arduino Uno por el cable, guarda en datos\ y, si .env tiene THINGSPEAK_KEY, envia al canal 1.
REM Antes de abrirlo, CIERRA el Monitor Serie (Arduino IDE o PlatformIO): el puerto lo usa un solo programa.
cd /d "%~dp0"
echo BLOODTEK - Puente USB: Arduino por cable a datos\ y a ThingSpeak (canal 1). Deja esta ventana abierta; Ctrl+C para salir.
REM Si existe el entorno virtual .venv (guia 6.3, paso 4) se usa su Python; si no, el del sistema.
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import serial, requests, dotenv" 2>nul || (echo Instalando dependencias... & "%PY%" -m pip install -r requirements.txt)
"%PY%" puente\puente_usb_thingspeak.py %*
pause
