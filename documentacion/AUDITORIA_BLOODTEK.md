# BloodTek 2: auditoría (fases 1 y 2)

Fecha: 2026-12-06. Solo lectura, sin cambios en el código. Rama `main`, 1 commit (`c4ab376`) y 14 archivos con cambios sin commit, más `wokwi_micropython/` sin seguimiento.

## Comprobaciones ejecutadas

| Comprobación | Resultado |
|---|---|
| `python -m unittest discover -s tests` | **67/67 OK** (2,0 s) |
| Compilación del Uno (`arduino-cli`, `arduino:avr:uno`) | OK: flash 17 900 B (55 %), RAM global 561 B (27 %) |
| SRAM libre después de iniciar la OLED | 455 B medidos en simavr el 2026-12-05 (≥ 400). **No se volvió a medir.** |
| `py_compile` de `wokwi_micropython/main.py` y `red.py` | Sintaxis OK (no se ejecutó en Wokwi) |
| Lectura pública de ThingSpeak 3610496 y 3610920 | Los dos canales tienen field1–field5 con los nombres correctos y ningún field6–8. **0 entradas en cada uno.** |
| Caché SQLite (solo lectura) | Esquema v2; `fuentes` 2, `lecturas` **0**, `eventos` 12 |
| `.gitignore` | Ignora `.env`, `config.local.json`, `secrets.h`, `.sqlite3`, `.zip`, `_archivo/` y `__pycache__/` |
| Claves en el historial de Git | Solo hay marcadores de ejemplo (`XXX…`, `ABC…`). Ninguna coincide con las claves privadas. |
| Remoto `origin` | `github.com/mrm0p/Blootek2`: «Repository not found» sin autenticar. El encargo dice `BloodTek2`: o es privado o el nombre tiene una errata. |

## Estado por módulo

| Módulo | Estado | Evidencia |
|---|---|---|
| Firmware Uno (`firmware_uno/`, PlatformIO) | FUNCIONAL VERIFICADO (compilación y pruebas estáticas). En la placa: NO VERIFICABLE en esta sesión | ISR solo con bandera, antirrebote en `loop()`, `millis()`, `F()`, JSON por `Serial.print` |
| Lógica compartida (`bloodtek_comun.h` y `puente/bloodtek_datos.py`) | FUNCIONAL VERIFICADO | Umbrales 70/140, 60/180 y 40/70 iguales en el Uno, MicroPython, el puente, el servidor y `app.js`. El simulador y el servidor importan `bloodtek_datos`. |
| Wokwi ESP32 MicroPython (`wokwi_micropython/`) | PARCIAL | Pines 34/35/32/13/12/14/27/21/22, 30 s por envío y 60 s de reintento. No se ejecutó. El proyecto en línea está sin actualizar y el canal 2 no tiene entradas. |
| Puente USB (`puente/`) | FUNCIONAL VERIFICADO (con POST a un servidor local). Con el canal real: PENDIENTE | Valida, guarda `estado.json` y `historial.csv`, envía como mínimo cada 15 s y reabre el puerto. La clave está en `.env`. |
| Simulador (`simulacion/`) | FUNCIONAL VERIFICADO (pruebas) | Solo usa la biblioteca estándar y reutiliza `bloodtek_datos` |
| Backend (`inicio.py`, `servidor/`) | FUNCIONAL VERIFICADO (pruebas). Sondeo real: NO VERIFICABLE (canales vacíos) | Sondeo cada 20 s (mínimo 15), esquema v2, eventos, `/api/exportar.csv` |
| Dashboard (`web/`) | PARCIAL | Las 5 pestañas y sus endpoints están cubiertos por las pruebas, con Resumen cada 5 s y reintento a los 5 s. Sin datos reales no se puede comprobar cómo se ve. |
| Configuración de ThingSpeak | FUNCIONAL VERIFICADO (lectura). Escritura: PENDIENTE | `config.local.json` tiene los dos canales y `.env` contiene `THINGSPEAK_KEY` |
| Seguridad de credenciales | FUNCIONAL VERIFICADO | No hay fugas en el árbol ni en el historial |
| Informe `BloodTek_Informe_Final(1).docx` (fuera del repo) | DESACTUALIZADO en puntos concretos | Ver P04 |

## Diferencias con la especificación del encargo

- **A. Wokwi `.ino`:** la versión oficial es MicroPython. El C++ está archivado en `_archivo/wokwi_esp32_cpp/`. Solo `CAMBIOS_CIERRE.md`, que es un registro histórico, nombra `wokwi_esp32/`. Correcto.
- **B. Cinco campos:** se cumple en el código y en los dos canales.
- **C. Un canal por fuente:** se cumple en `config.local.json`, el puente y `main.py`.
- **Pulsador:** el encargo dice D3. El código usa **D2/INT0** porque el montaje físico lo tiene en D2 y no se puede tocar (decisión del usuario, 2026-12-06). Es una diferencia justificada; el informe es lo que hay que poner al día.
- **field3/field4:** el código publica el nivel numérico (0 bajo, 1 normal, 2 alto), no el texto NORMAL/ALERTA/CRÍTICO. Es una decisión del cierre del 2026-12-05 y no se considera un error.

## Problemas prioritarios (máx. 10)

| ID | Prioridad | Problema | Archivo / lugar | Propuesta | ¿Comprobado? |
|---|---|---|---|---|---|
| P01 | 2–3 | Los canales 1 y 2 tienen **0 entradas**: la cadena completa nunca ha funcionado con los canales nuevos | ThingSpeak | Hacer una prueba controlada: una sesión del puente y una de Wokwi | Sí (lectura) |
| P02 | 3 | El proyecto Wokwi en línea no tiene los archivos de `wokwi_micropython/` ni la clave del canal 2 | wokwi.com/projects/481988403716087809 | El usuario sigue el paso 2 de `LO_QUE_FALTA.md` | No (manual) |
| P03 | 2–3 | El puente no se ha ejecutado con el Uno físico contra el canal 1 | `puente/puente_usb_thingspeak.py` | Una sesión de unos 2 min sin datos inventados | No (requiere la placa) |
| P04 | 7 | El informe .docx dice pulsador **D3/INT1** y en su árbol aparece `sketch.ino` en Wokwi | Informe (fuera del repo) | Cambiar a D2/INT0 y `main.py`/`red.py` | Sí (texto del docx) |
| P05 | 4–5 | La caché tiene 0 lecturas, así que no se puede validar el dashboard con datos reales | `database/bloodtek_cache.sqlite3` | Se resuelve con P01; después, revisar las 5 pestañas | Sí |
| P06 | — | Hay 14 archivos modificados y 5 borrados sin commit, y `wokwi_micropython/` no tiene seguimiento | Git | Hacer commit cuando se autorice | Sí |
| P07 | — | El remoto `Blootek2` no es accesible y no coincide con `BloodTek2` | `.git/config` | El usuario confirma la URL | Sí |
| P08 | 7 | Nombre del canal 1: «Bloodtek Arduino» (t minúscula). `LO_QUE_FALTA.md` 1.1 todavía dice «Blootek» | ThingSpeak, `LO_QUE_FALTA.md` | Cambiarlo en ThingSpeak y actualizar el paso | Sí |
| P09 | Seguridad | Si el proyecto Wokwi es público, la clave pegada en `main.py` queda a la vista | Wokwi | Hacerlo privado o rotar la clave después de la demo (`LO_QUE_FALTA.md` 2.8) | Riesgo documentado |
| P10 | 7 | Hay 4 documentos de seguimiento que se solapan (`LO_QUE_FALTA`, `AUDITORIA_PRE_THINGSPEAK`, `PLAN_DE_PRUEBAS`, `CAMBIOS_CIERRE`) | `documentacion/` | No borrarlos; `ESTADO_ACTUAL_BLOODTEK.md` sirve de índice | Sí |

No se encontraron errores de código que impidan arrancar, recibir, publicar o recuperar datos (prioridades 1–4 de la fase 3). Lo que falta es verificar la integración real y poner al día la documentación.
