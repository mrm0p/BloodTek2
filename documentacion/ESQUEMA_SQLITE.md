# Esquema relacional local de BloodTek

<!-- ACTUALIZADO (5-dic-2026, cierre): esquema v2 con field1-field5; la base anterior se archiva. -->

ThingSpeak es el histórico remoto de cada fuente. SQLite (`database/bloodtek_cache.sqlite3`) guarda una copia local de registros **efectivamente sincronizados por `inicio.py`**, no todo el histórico remoto si el servidor no estaba funcionando.

Versión del esquema: **2** (`PRAGMA user_version = 2`, 5-dic-2026). Guarda los 5 campos que publican los dos canales nuevos (field1–field5) y el estado general calculado por el panel.

```mermaid
erDiagram
    FUENTES ||--o{ LECTURAS : genera
    FUENTES ||--o{ EVENTOS : registra
    FUENTES {
      TEXT id PK "arduino o wokwi"
      INTEGER channel_id "ThingSpeak Channel ID"
      TEXT descripcion
    }
    LECTURAS {
      INTEGER id PK
      TEXT fuente_id FK
      INTEGER serie "0 y sube si el canal se vacía"
      INTEGER entry_id "ID remoto por canal"
      TEXT fecha_utc
      INTEGER glucosa "field1, 40-250"
      INTEGER bacterias "field2, 0-100"
      INTEGER estado_glucosa_codigo "field3, 0 bajo 1 normal 2 alto"
      INTEGER estado_bacterias_codigo "field4"
      INTEGER alerta "field5, 0 o 1"
      INTEGER estado_codigo "calculado, 0 normal 1 alerta 2 critico"
    }
    EVENTOS {
      INTEGER id PK
      TEXT fecha_utc
      TEXT fuente_id FK
      TEXT nivel
      TEXT detalle
    }
```

- `UNIQUE(fuente_id, serie, entry_id)` impide duplicar registros al consultar varias veces el mismo canal.
- Los `CHECK` de SQLite aplican límites físicos de la simulación.
- Las claves foráneas `LECTURAS.fuente_id` y `EVENTOS.fuente_id` mantienen el vínculo con la fuente de origen.
- El índice `(fuente_id, fecha_utc)` facilita consultar el historial por fuente.
- Las fechas se guardan en **UTC** (como las entrega ThingSpeak). El panel las convierte a la hora local solo al mostrarlas.

## La columna `serie` (canal reiniciado)

ThingSpeak numera las entradas de cada canal (`entry_id` 1, 2, 3…). Si alguien usa **Clear Channel**, el canal queda vacío y vuelve a numerar desde 1. Antes, esas lecturas nuevas tenían el mismo `entry_id` que otras ya guardadas y se descartaban como duplicadas.

Ahora, si la última entrada que llega tiene un `entry_id` **menor** que el mayor guardado de esa fuente y una fecha **más nueva**, el servidor:

1. sube la `serie` de esa fuente (0 → 1 → 2…);
2. guarda en `eventos` un aviso «Canal reiniciado»;
3. sigue guardando las lecturas nuevas en la serie nueva.

Las lecturas viejas no se tocan: quedan en su serie.

## Cambio de versión: la base anterior se archiva, no se migra

Las versiones 0 y 1 guardaban otros campos (infección, LED, zumbador, secuencia, encendido) de **otros
canales**. Como los canales y los campos son nuevos, no tiene sentido mezclar los datos. Al arrancar,
`servidor/almacen.py` mira `PRAGMA user_version`:

1. Si ya vale 2, no hace nada.
2. Si vale menos, **renombra** la base como `database/bloodtek_cache_v<N>_archivada_<fecha_hora>.sqlite3`
   (con `os.replace`: no se borra ni se copia nada a medias) y crea una nueva con `schema.sql`.
3. La terminal lo avisa con `[BASE] ...`. Si no se pudo renombrar (archivo abierto en otro programa),
   el servidor no arranca y explica el motivo.

La base archivada se puede abrir con cualquier visor de SQLite para consultar las lecturas viejas.

## Consultas para explicar al profesor

```sql
SELECT f.id AS fuente, COUNT(l.id) AS total
FROM fuentes AS f LEFT JOIN lecturas AS l ON l.fuente_id = f.id
GROUP BY f.id;

SELECT fuente_id, serie, entry_id, fecha_utc, glucosa, bacterias, alerta, estado_codigo
FROM lecturas ORDER BY fecha_utc DESC LIMIT 20;

SELECT fuente_id, estado_codigo, COUNT(*) AS lecturas, SUM(alerta) AS con_alerta
FROM lecturas GROUP BY fuente_id, estado_codigo;  -- 0 normal, 1 alerta, 2 crítico

SELECT fuente_id, ROUND(AVG(glucosa),1) AS promedio_glucosa, MIN(glucosa) AS minimo, MAX(glucosa) AS maximo
FROM lecturas GROUP BY fuente_id;

SELECT fuente_id, serie, COUNT(*) AS lecturas, MIN(fecha_utc) AS desde, MAX(fecha_utc) AS hasta
FROM lecturas GROUP BY fuente_id, serie;  -- cuántas veces se reinició cada canal
```
