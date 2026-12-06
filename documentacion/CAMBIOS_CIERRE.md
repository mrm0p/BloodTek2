# BloodTek — Cambios del cierre del proyecto (5-dic-2026)

Antes de empezar se guardó una copia de todo en `respaldo_20261205_antes_de_cierre_final.zip`. Lo que
se retiró no se borró: está en `_archivo/cierre_20261205/` (en `.gitignore`, porque contiene claves).

## Firmware

| Archivo | Cambio | Motivo |
|---|---|---|
| `firmware_uno/src/main.cpp` | **Nuevo** (sustituye a `arduino/BloodTek_Uno_ThingSpeak/*.ino`). Mismos pines (A0, A1, D7, D6, D5, D3, OLED 0x3C en A4/A5) y 9600 baudios. Línea JSON cada 30 s, botón por interrupción (FALLING en INT1, la ISR solo pone una bandera), antirrebote de 200 ms en `loop()`, tres temporizadores con `millis()` (lectura 250 ms, pantalla 1 s, JSON 30 s), sin `delay()` ni `String`, prototipos, `#include <Arduino.h>`, medida de RAM después de `oled.begin()`, comprobación I2C de la OLED. Sin ESP-01. | 2.1–2.7: formato JSON, interrupción, sin bloqueos, RAM ≥ 400 B (455 B), PlatformIO. El ESP-01 está descartado. |
| `firmware_uno/include/bloodtek_comun.h` | **Nuevo**. Rangos, umbrales y tiempos como constantes; clasificación (niveles, estado general, LED, alerta); `Antirrebote`; `imprimirJson()` campo por campo con `F()`; textos en PROGMEM. | 2.3: los mismos umbrales y el mismo JSON en el Uno y en el ESP32, escritos una sola vez. |
| `firmware_uno/platformio.ini` | **Nuevo**. `env:uno`, 9600 baudios en el monitor, `lib_deps` de Adafruit SSD1306 y GFX, avisos `-Wall -Wextra`. | 2.7. |
| `wokwi_esp32/sketch.ino` | **Nuevo** (sustituye a `wokwi/`, que era un Uno con un ESP-01 dibujado). ESP32: ADC de 12 bits en GPIO34/35 pasado a la escala del Uno (`>> 2`), LEDs en GPIO25/26/27, botón GPIO13 con `INPUT_PULLUP` e interrupción, OLED en 21/22. Wi-Fi `Wokwi-GUEST` canal 6 sin bloquear y con reconexión cada 15 s; HTTP a ThingSpeak cada 30 s; éxito solo con 200 y cuerpo distinto de «0»; mínimo 15 s entre envíos; no publica si está apagado. `w` en el Monitor Serie simula la caída del Wi-Fi. | Sección 4. En Wokwi el ESP-01 no se simula; el ESP32 sí tiene Wi-Fi. |
| `wokwi_esp32/bloodtek_comun.h` | Copia idéntica de la cabecera del Uno (una prueba comprueba que son iguales byte a byte). | Wokwi solo ve los archivos del proyecto: no puede usar `../include`. |
| `wokwi_esp32/diagram.json` | **Nuevo**. `wokwi-esp32-devkit-v1`, potenciómetros a 3V3, LEDs con 220 Ω, botón, OLED a 3V3; rótulos en todos los componentes y leyenda de colores; cables ortogonales con 3 cruces (el mínimo posible con estos pines). | Sección 4: la rúbrica evalúa el diseño. |
| `wokwi_esp32/secrets.example.h` | **Nuevo**. Plantilla con `THINGSPEAK_WRITE_KEY` de ejemplo. | La clave real no se versiona. |
| `wokwi_esp32/secrets.h` | **Nuevo, privado** (en `.gitignore`). Clave del canal 2. | Para pegar en Wokwi. |
| `wokwi_esp32/libraries.txt` | **Nuevo**. Adafruit SSD1306 y Adafruit GFX Library. | Wokwi instala las bibliotecas desde aquí. |

## Puente, simulador y datos

| Archivo | Cambio | Motivo |
|---|---|---|
| `puente/puente_usb_thingspeak.py` | **Movido y reescrito** (antes en `herramientas/`). Solo procesa líneas que empiezan por `{`; `json.loads` con try/except y validación de claves, tipos, rangos y coherencia; `[WARN]` y sigue. Reintenta si salta `SerialException`. Guarda **siempre** en `estado.json` e `historial.csv`. POST con `requests` a `https://api.thingspeak.com/update`, `timeout=10`, éxito = 200 y cuerpo distinto de «0», mínimo 15 s entre envíos (también tras reiniciar), `RequestException` se registra y se sigue. La clave sale del `.env` (`THINGSPEAK_KEY`); sin clave, solo local. Detecta `.env.txt`. Opciones `--puerto`, `--listar`, `--stdin`, `--sin-thingspeak`, `--exportar`. | Sección 3. Antes pedía la clave por teclado y no usaba `.env`. |
| `puente/bloodtek_datos.py` | **Movido y actualizado** (antes en `herramientas/`). JSON nuevo (sin «zumbador»; `estado_general`, `led_activo`, `alerta`, `pulsaciones`), campos `field1`–`field5`, `estado.json` atómico con recuperación si está dañado, `historial.csv` con encabezado y BOM, cola en memoria si Excel lo bloquea. | 2.2, 2.3 y sección 3. Lo comparten el puente, el simulador y el panel. |
| `puente/__init__.py` | **Nuevo**. | Para que el panel importe `from puente import bloodtek_datos`. |
| `simulacion/simulador.py` | **Actualizado**. Usa `puente/bloodtek_datos.py`, el JSON nuevo, evento al **activarse la alerta** (`manejar_alerta`), `--prob-error` para provocar líneas dañadas (ValueError) y resumen final. | Sección 5. |
| `requirements.txt` | pyserial, requests y python-dotenv con rangos de versión. | 3. |
| `.env.example` | **Nuevo** con `THINGSPEAK_KEY=` vacío, opciones y explicación. | 3. |
| `.env` | **Nuevo, privado** (en `.gitignore`). Clave del canal 1. | 3. |
| `.gitignore` | Añadidos `.env`, `.env.txt`, `wokwi_esp32/secrets.h`, `datos/*` (salvo su README), `.pio/`. | Que ninguna clave ni dato personal llegue a GitHub. |
| `datos/README.md` | **Nuevo**. Qué archivo escribe cada programa. | Documentar la persistencia local. |
| `PUENTE_USB.bat`, `iniciar.sh` | Rutas a `puente/`; comprueban las tres dependencias; el `.bat` usa el `.venv` si existe. | 3: mantener los lanzadores. |

## Panel web y servidor

| Archivo | Cambio | Motivo |
|---|---|---|
| `servidor/logica.py` | Lee `field1`–`field5`; comprueba que los códigos y la alerta correspondan a los valores; tres estados (NORMAL, ALERTA, CRÍTICO). | Campos nuevos de ThingSpeak. Un equipo apagado ya no publica. |
| `servidor/almacen.py`, `database/schema.sql` | Esquema **v2** con los campos nuevos. Una base anterior se **renombra** (`..._v1_archivada_<fecha>.sqlite3`) y se empieza otra; se quitó la migración v0 → v1. | Canales nuevos: no mezclar datos de otros campos. |
| `servidor/analisis.py` | Tres estados; ya no excluye lecturas «apagado». | Mismo motivo. |
| `inicio.py` | Columnas nuevas del CSV de exportación; aviso `[BASE]` al archivar la base; título. | Mismo motivo. |
| `web/app.js`, `web/index.html` | Tres estados, «alerta SÍ/NO» en la tarjeta del sistema, «Wokwi (ESP32 simulado)», textos de la tabla del CSV. | Mismo motivo. |
| `config.local.json` | Channel ID y Read API Key de los canales 3610496 y 3610920. | Canales nuevos (archivo privado). |
| `herramientas/comprobar_canales.py` | Muestra glucosa, bacterias, sus niveles, la alerta y el estado. | Campos nuevos. |

## Pruebas, herramientas y documentación

| Archivo | Cambio | Motivo |
|---|---|---|
| `tests/test_sistema.py` | **Reescrito**: 66 pruebas. Panel, SQLite y API HTTP; formato JSON y umbrales; archivos locales; puente con sesión falsa, reloj falso y servidor HTTP local; firmware (compila la cabecera con `g++` y compara su JSON con Python en las 42 622 combinaciones, antirrebote, pines, sin `delay()`/`String`); conexiones del `diagram.json`; simulador; ninguna Write API Key en archivos versionados. | Comprobar todo sin placa y sin escribir en los canales reales. |
| `.vscode/tasks.json` | Texto del puente (clave en `.env`) y tarea nueva «Simulación Python». | Coherencia con el puente nuevo. |
| `BloodTek_ThingSpeak.code-workspace` | Segunda carpeta `firmware_uno` para PlatformIO. | PlatformIO busca `platformio.ini` en la raíz de una carpeta del workspace. |
| `README.md` | **Reescrito**. | Arquitectura y arranque nuevos. |
| `documentacion/GUIAS_PASO_A_PASO.md` | **Nuevo**: guías 6.1 ThingSpeak, 6.2 Wokwi y 6.3 laptop. | Sección 6. |
| `documentacion/FORMATO_DATOS.md` | **Nuevo**: tabla JSON, campos de ThingSpeak y salidas serie. | 2.2 y entregables. |
| `documentacion/PLAN_DE_PRUEBAS.md` | **Nuevo**: T01–T18 y lista de capturas. | Sección 7. |
| `documentacion/ESQUEMA_SQLITE.md` | Esquema v2 y archivado de la base anterior. | Coherencia. |

## Cambio posterior (6-dic-2026)

| Archivo | Cambio | Motivo |
|---|---|---|
| `firmware_uno/src/main.cpp` | Botón en **D2** (INT0) en lugar de D3. | El Uno físico tiene el botón cableado en D2 y el montaje no se puede cambiar. |

## Retirado a `_archivo/cierre_20261205/`

`arduino/` (sketch con línea DATA y ESP-01; contiene claves y una contraseña Wi-Fi), `wokwi/` (Uno +
ESP-01), `herramientas/bloodtek_datos.py`, `herramientas/puente_usb_thingspeak.py`,
`README_PRIMERO.md`, `GUIA_ARRANQUE.md` y `documentacion/PRUEBAS_Y_EVIDENCIAS.md`.
