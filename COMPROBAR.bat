@echo off
cd /d "%~dp0"
python -m unittest discover -s tests -v
python herramientas\comprobar_canales.py
pause
