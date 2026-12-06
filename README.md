# BloodTek

<!-- REESCRITO (5-dic-2026, cierre del proyecto): Uno por USB + puente, ESP32 en Wokwi con Wi-Fi, JSON por serie. -->

Proyecto educativo de IoT: dos potenciómetros simulan **glucosa** (40–250 mg/dL) y **bacterias**
(0–100 %). Cada 30 s el equipo clasifica los valores, enciende un LED (verde, amarillo o rojo), los
muestra en una OLED y los envía a ThingSpeak. Un panel web en Python muestra los dos canales.

> Datos **simulados** con potenciómetros: no sirve para diagnósticos médicos.

```
VERSIÓN A (física)
Arduino Uno ──USB, JSON cada 30 s──► puente Python ──► datos/historial.csv + datos/estado.json
                                         └── .env con THINGSPEAK_KEY ──► Canal 1 «BloodTek Arduino» ─┐
VERSIÓN B (simulada)                                                                                    ├─► panel http://127.0.0.1:8000
ESP32 en wokwi.com ──Wi-Fi Wokwi-GUEST, HTTP cada 30 s──────────────────► Canal 2 «BloodTek Wokwi» ───┘
```

El panel prefiere el canal 1; si lleva más de 135 s sin datos, pasa al canal 2 y avisa.

## Arranque rápido

La primera vez, sigue las guías de [documentacion/GUIAS_PASO_A_PASO.md](documentacion/GUIAS_PASO_A_PASO.md)
(6.1 ThingSpeak, 6.2 Wokwi y 6.3 laptop). Después, cada vez:

| Qué | Linux | Windows |
|---|---|---|
| Puente USB (Uno → ThingSpeak) | `./iniciar.sh --usb` | `PUENTE_USB.bat` |
| Panel web | `./iniciar.sh` | `INICIAR.bat` |
| Pruebas + comprobar canales | `./iniciar.sh --comprobar` | `COMPROBAR.bat` |
| Simulación sin placa | `python3 simulacion/simulador.py` | `python simulacion\simulador.py` |

También desde VS Code: **Terminal → Ejecutar tarea…** (tareas «BloodTek: …»).

**Recomendación para el firmware del Uno: PlatformIO** (extensión de VS Code). Usa el mismo editor que
el resto del proyecto, instala solo las bibliotecas de `platformio.ini` (las versiones quedan fijadas)
y compila `src/main.cpp` como C++ normal. El Arduino IDE también sirve (guía 6.3, paso 5).

## Hardware

| Elemento | Arduino Uno (versión A) | ESP32 DevKit v1 en Wokwi (versión B) |
|---|---|---|
| Potenciómetro glucosa | A0 | GPIO34 (ADC1, a 3V3) |
| Potenciómetro bacterias | A1 | GPIO35 (ADC1, a 3V3) |
| LED rojo / amarillo / verde | D7 / D6 / D5 | GPIO25 / 26 / 27, con 220 Ω |
| Pulsador a GND (`INPUT_PULLUP`, interrupción) | D3 (INT1) | GPIO13 |
| OLED SSD1306 0x3C | SDA A4, SCL A5 | SDA 21, SCL 22, VCC a 3V3 |
| Serie | 9600 baudios | 115200 baudios |

## Reglas

- **Glucosa:** bajo < 70, normal 70–140, alto > 140 mg/dL. **Bacterias:** normal < 40 %, alto ≥ 40 %.
- **Estado general:** normal (LED verde) si las dos están en normal; alerta (amarillo) si la glucosa
  está entre 60 y 180 y las bacterias por debajo de 70 %; crítico (rojo) en el resto.
- **Alerta:** equipo encendido y alguna variable fuera de lo normal.
- El botón **apaga o enciende** el equipo. Apagado, la línea JSON sigue saliendo y se guarda en el PC,
  pero no se publica en ThingSpeak.
- Los umbrales están **una sola vez** en `bloodtek_comun.h` (C++) y en `puente/bloodtek_datos.py`
  (Python); las pruebas comprueban que coinciden.

Formato JSON, campos de ThingSpeak y ejemplos de salida: [documentacion/FORMATO_DATOS.md](documentacion/FORMATO_DATOS.md).

## Carpetas

| Carpeta / archivo | Contenido |
|---|---|
| `firmware_uno/` | Firmware del Uno para PlatformIO: `src/main.cpp`, `include/bloodtek_comun.h`, `platformio.ini`. |
| `wokwi_esp32/` | Proyecto de Wokwi: `sketch.ino`, `diagram.json`, `bloodtek_comun.h` (copia), `libraries.txt`, `secrets.example.h`. |
| `puente/` | Puente USB → ThingSpeak y `bloodtek_datos.py` (formato, umbrales y archivos locales). |
| `simulacion/` | Simulador en Python (solo biblioteca estándar). |
| `datos/` | Lo que guardan el puente y el simulador (`historial.csv`, `estado.json`, `exportaciones/`). No se versiona. |
| `inicio.py`, `servidor/`, `web/`, `database/` | Panel web: servidor Python, página y caché SQLite. |
| `herramientas/comprobar_canales.py` | Lee los dos canales sin publicar nada. |
| `tests/` | 66 pruebas automáticas: `python -m unittest discover -s tests -v`. |
| `documentacion/` | Guías, formato de datos, plan de pruebas, cambios del cierre y esquema SQLite. |
| `_archivo/` | Versiones retiradas (no se versiona: contiene claves antiguas). |

## Archivos privados (nunca a GitHub ni al informe)

| Archivo | Contenido | Plantilla versionada |
|---|---|---|
| `.env` | `THINGSPEAK_KEY` = Write API Key del canal 1 | `.env.example` |
| `wokwi_esp32/secrets.h` | `THINGSPEAK_WRITE_KEY` del canal 2 | `wokwi_esp32/secrets.example.h` |
| `config.local.json` | Channel ID y Read API Key de los dos canales (para el panel) | `config.example.json` |

Los tres están en `.gitignore`, y una prueba automática falla si alguna Write API Key aparece en otro
archivo del proyecto.

## Más documentación

- [Guías paso a paso](documentacion/GUIAS_PASO_A_PASO.md) (6.1 ThingSpeak, 6.2 Wokwi, 6.3 laptop y problemas frecuentes)
- [Formato de datos](documentacion/FORMATO_DATOS.md)
- [Plan de pruebas y capturas](documentacion/PLAN_DE_PRUEBAS.md)
- [Cambios del cierre](documentacion/CAMBIOS_CIERRE.md)
- [Esquema SQLite](documentacion/ESQUEMA_SQLITE.md)
