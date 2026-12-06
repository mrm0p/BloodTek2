# Carpeta `datos/`

Aquí escriben sus archivos el puente USB y el simulador. Todo lo de esta carpeta, salvo este README, está en `.gitignore`.

| Archivo | Lo escribe | Contenido |
|---|---|---|
| `estado.json` | puente USB | Última lectura válida (mismo JSON que manda el Uno), último descarte, último envío a ThingSpeak y contadores. Se guarda de forma atómica (temporal y luego renombrado). Si está dañado al arrancar, se aparta como `estado.json.corrupto-<fecha>` y se empieza de cero. |
| `historial.csv` | puente USB | Una fila por lectura válida, con encabezado. Se crea si no existe. `alerta` y `encendido` van como 0/1. |
| `exportaciones/` | `--exportar` | Copias del historial que se pueden abrir en Excel sin bloquear el original. |
| `simulacion/` | simulador | Los mismos archivos, pero de lecturas simuladas (no se mezclan con las reales). |

La caché SQLite del panel web **no** está aquí: está en `database/bloodtek_cache.sqlite3`.
