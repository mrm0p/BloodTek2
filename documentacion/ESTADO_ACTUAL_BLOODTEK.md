# BloodTek 2: estado actual y contexto de trabajo

Última actualización: 2026-12-06, 22:15 UTC. Este documento basta para retomar el trabajo sin releer el proyecto.

## 1. Qué es y qué se está haciendo
BloodTek es un prototipo educativo IoT, no un dispositivo médico. Simula glucosa (40–250 mg/dL) y un indicador bacteriano (0–100 %) con potenciómetros. El trabajo actual es **cerrar la integración**:

```
Arduino Uno ─USB─> puente Python ─> ThingSpeak canal 1 (3610496) ─┐
ESP32 Wokwi (MicroPython) ─Wi-Fi─> ThingSpeak canal 2 (3610920) ─┼─> backend (inicio.py, cada 20 s) ─> SQLite ─> panel web
```

Reglas del encargo: no tocar código sin autorización por ID, no hacer commit ni push sin permiso, no mostrar claves, no publicar datos de prueba en los canales reales y no cambiar umbrales ni pines.

## 2. Cronología de esta sesión
1. **Fases 1 y 2, auditoría:** ver `AUDITORIA_BLOODTEK.md`, con los problemas P01–P10. No se encontraron errores de código bloqueantes.
2. **P04:** en el informe `~/Downloads/BloodTek_Informe_Final(1).docx` el pulsador pasó de D3/INT1 a D2/INT0 (4 cambios). El respaldo es `…(1)_respaldo_antes_D2_20261206.docx`.
3. **P08:** el paso 1.1 de `LO_QUE_FALTA.md` ya está al día. Falta que el usuario cambie el nombre del canal a mano en la web de ThingSpeak, porque no hay User API Key en el proyecto.
4. **P06:** commit local `e950217` (20 archivos: Wokwi MicroPython, D2 en el Uno, documentos). **Sin push.**
5. **Integración Wokwi:**
   - Bloqueo encontrado: el proyecto Wokwi en línea, que es público, ejecutaba la versión vieja de 8 campos con la Write key de un canal antiguo.
   - Se generó `datos/wokwi_main.py` y el usuario lo pegó en Wokwi.
   - Se arrancó el backend.
   - **Recorrido verificado:** las entradas 1–3 del canal 2 coinciden en ThingSpeak, SQLite, `/api/estado` y el panel.

## 3. Estado por tramo

| Tramo | Estado |
|---|---|
| Wokwi → canal 2 → backend → SQLite → panel | **VERIFICADO de extremo a extremo** (06-dic, 22:08–22:10 UTC) |
| Uno → puente → canal 1 → backend → SQLite → panel | **VERIFICADO de extremo a extremo** (06-dic, 22:34 UTC): entradas 1–3 (119/27, NORMAL) iguales en ThingSpeak, SQLite y `/api/estado`. El Uno tenía grabado el firmware viejo (CSV y ESP-01); se le grabó el de `firmware_uno/` (commit e950217, código sin cambios) con permiso del usuario. RAM libre medida en la placa: 455 B. |
| Pruebas automáticas | 67/67 OK. El Uno compila (17 900 B de flash, 561 B de RAM) |
| Git | `main` va 1 commit por delante de `origin/main`. Sin seguimiento: `.claude/` (excluida a propósito). Este archivo se modificó después del commit. |

## 4. Credenciales (solo dónde están, nunca los valores)
| Clave | Canal | Archivo (todos ignorados por Git) |
|---|---|---|
| Write | 1 (3610496) | `.env` → `THINGSPEAK_KEY` |
| Write | 2 (3610920) | `_archivo/wokwi_esp32_cpp/secrets.h` (fuente) y `datos/wokwi_main.py` (copia para pegar en Wokwi). Confirmada por las publicaciones reales. |
| Read | 1 y 2 | `config.local.json` |

En el repositorio, `wokwi_micropython/main.py` siempre lleva el texto de ejemplo `'PEGA_AQUI_WRITE_KEY_CANAL2'`.

## 5. Pendientes, por prioridad
1. **Seguridad:** regenerar en ThingSpeak la Write key antigua que estuvo expuesta en el Wokwi público. La del canal 2 también es visible mientras el proyecto siga público: regenerarla después de la demo y volver a generar `datos/wokwi_main.py`.
2. **Write key del canal 1:** el usuario la pegó en el chat el 06-dic. Regenerarla en ThingSpeak y actualizar `.env` (`THINGSPEAK_KEY`).
3. **P08:** cambiar el nombre del canal 1 a «BloodTek Arduino» en ThingSpeak (lo hace el usuario).
4. **Informe:** su árbol de carpetas todavía muestra `sketch.ino` en Wokwi (no autorizado aún).
5. **P07:** el remoto `github.com/mrm0p/Blootek2` no es accesible; confirmar la URL antes de cualquier push.
6. **P09:** valorar hacer privado el proyecto Wokwi.

## 6. Cómo retomar
- Backend: `.venv/bin/python inicio.py` y abrir http://127.0.0.1:8000. Se comprueba con `/api/salud` y `/api/estado`.
- Pruebas: `.venv/bin/python -m unittest discover -s tests`.
- Ver un canal: `https://api.thingspeak.com/channels/<ID>/feeds.json?results=10`.
- Compilar el Uno: `arduino-cli` del Arduino IDE (`~/Downloads/arduino-ide_2.3.10_Linux_64bit/…/arduino-cli`, placa `arduino:avr:uno`).

## 7. Decisiones técnicas vigentes
- Pulsador del Uno en **D2/INT0** (el montaje físico no se cambia).
- Wokwi = ESP32 **MicroPython** (`wokwi_micropython/`). El C++ y el ESP-01 están archivados.
- field1 glucosa, field2 bacterias, field3/field4 nivel (0 bajo, 1 normal, 2 alto), field5 alerta. No hay field6–8. Un equipo APAGADO no publica.
- Umbrales: NORMAL con glucosa 70–140 y bacterias < 40; ALERTA con glucosa 60–180 y bacterias < 70; CRÍTICO en el resto.
- Frecuencias: 30 s por envío (en Wokwi son de hecho 45–80 s porque la simulación va lenta), mínimo 15 s entre escrituras, backend cada 20 s, panel cada 5 s y caducidad a los 135 s.
- Caché SQLite con esquema v2, sin duplicados (fuente + entry_id).

## 8. Documentos relacionados (no se duplican)
`AUDITORIA_BLOODTEK.md` (problemas P01–P10), `LO_QUE_FALTA.md` (pasos manuales), `PLAN_DE_PRUEBAS.md`, `CAMBIOS_CIERRE.md` (historial de cambios) y `AUDITORIA_PRE_THINGSPEAK.md` (auditoría anterior).
