PRAGMA foreign_keys=ON;
-- BloodTek: caché local del panel. Esquema versión 2 (PRAGMA user_version = 2), 5-dic-2026.
-- Los canales nuevos publican 5 campos (field1-field5). Una base de una versión anterior (otros campos
-- y otros canales) NO se mezcla: servidor/almacen.py la renombra como ..._v<N>_archivada_<fecha>.sqlite3
-- y crea una nueva con este esquema.
CREATE TABLE IF NOT EXISTS fuentes (
 id TEXT PRIMARY KEY CHECK(id IN ('arduino','wokwi')),
 channel_id INTEGER NOT NULL DEFAULT 0,
 descripcion TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lecturas (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 fuente_id TEXT NOT NULL REFERENCES fuentes(id),
 serie INTEGER NOT NULL DEFAULT 0 CHECK(serie >= 0), -- sube cuando el canal se vacía con «Clear Channel» y ThingSpeak vuelve a numerar desde 1
 entry_id INTEGER NOT NULL,
 fecha_utc TEXT NOT NULL,
 glucosa INTEGER NOT NULL CHECK(glucosa BETWEEN 40 AND 250),                                -- field1 (mg/dL)
 bacterias INTEGER NOT NULL CHECK(bacterias BETWEEN 0 AND 100),                             -- field2 (%)
 estado_glucosa_codigo INTEGER NOT NULL CHECK(estado_glucosa_codigo BETWEEN 0 AND 2),       -- field3: 0 bajo, 1 normal, 2 alto
 estado_bacterias_codigo INTEGER NOT NULL CHECK(estado_bacterias_codigo BETWEEN 0 AND 2),   -- field4: mismo código
 alerta INTEGER NOT NULL CHECK(alerta IN (0,1)),                                            -- field5
 estado_codigo INTEGER NOT NULL CHECK(estado_codigo BETWEEN 0 AND 2),                       -- calculado: 0 normal, 1 alerta, 2 crítico
 UNIQUE(fuente_id, serie, entry_id)
);
CREATE INDEX IF NOT EXISTS idx_lecturas_fuente_fecha ON lecturas(fuente_id,fecha_utc DESC);
CREATE TABLE IF NOT EXISTS eventos (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 fecha_utc TEXT NOT NULL,
 fuente_id TEXT REFERENCES fuentes(id),
 nivel TEXT NOT NULL CHECK(nivel IN ('INFO','AVISO','ERROR')),
 detalle TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_eventos_fecha ON eventos(fecha_utc DESC);
