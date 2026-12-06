# BloodTek 2: estado actual

Última actualización: 2026-12-06

- **Fase actual:** fase 3, correcciones autorizadas una por una. P04 hecho. P08: la guía ya está al día y falta el cambio manual en ThingSpeak. P06 espera autorización: no se ha hecho commit ni push.
- **Última fase completada:** fases 1 y 2 (auditoría y comparación). Detalle en `AUDITORIA_BLOODTEK.md`.
- **Archivos modificados en esta sesión:** `documentacion/AUDITORIA_BLOODTEK.md`, este archivo, `documentacion/LO_QUE_FALTA.md` (paso 1.1) y, fuera del repositorio, `~/Downloads/BloodTek_Informe_Final(1).docx`: 4 cambios de D3/INT1 a D2/INT0, con respaldo en `…(1)_respaldo_antes_D2_20261206.docx`. No se tocó código.
- **Pendiente en el informe:** su árbol de carpetas todavía muestra `sketch.ino` en Wokwi. No estaba en la autorización de P04.
- **Pruebas ejecutadas:** unittest 67/67 OK, compilación del Uno OK (17 900 B de flash y 561 B de RAM), `py_compile` de MicroPython OK y lectura pública de los dos canales (5 campos cada uno, 0 entradas).
- **Pruebas pendientes (manuales):** Wokwi en ejecución, puente con el Uno físico, escritura real en los canales 1 y 2, dashboard con datos reales y nueva medición de la SRAM libre.

## Problemas pendientes
Los IDs P01–P10 están en `AUDITORIA_BLOODTEK.md`. Los bloqueantes son P01–P03: ninguna fuente ha escrito todavía en los canales nuevos.

## Próxima tarea
1. El usuario hace el paso 2 de `LO_QUE_FALTA.md` (Wokwi y la clave del canal 2) y ejecuta el puente con el Uno.
2. Leer los dos canales: `entry_id`, field1–5 e intervalo de unos 30 s.
3. Fase 6: comprobar el dashboard con esos datos.

## Decisiones técnicas vigentes
- Pulsador en **D2/INT0** (el montaje físico no se cambia). El informe que dice D3/INT1 está desactualizado.
- Wokwi = ESP32 **MicroPython** (`wokwi_micropython/`). El C++ y el ESP-01 están archivados.
- field3/field4 = nivel numérico (0 bajo, 1 normal, 2 alto) y field5 = alerta. No hay field6–8. Un equipo APAGADO no publica.
- Claves: canal 1 en `.env` (`THINGSPEAK_KEY`); canal 2 solo dentro de Wokwi. No se publican datos de prueba en los canales reales.
- Caché SQLite: esquema v2. La v1 está archivada en `database/*_v1_archivada_*`.

## Documentos relacionados (no se duplican)
`LO_QUE_FALTA.md` (pasos manuales), `PLAN_DE_PRUEBAS.md`, `CAMBIOS_CIERRE.md` (historial de cambios) y `AUDITORIA_PRE_THINGSPEAK.md` (auditoría anterior).
