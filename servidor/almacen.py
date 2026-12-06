"""SQLite secundario: caché histórico local de lecturas ya leídas de ThingSpeak.

ACTUALIZADO (5-dic-2026, cierre del proyecto): esquema versión 2 con los 5 campos nuevos (glucosa,
bacterias, estado_glucosa_codigo, estado_bacterias_codigo, alerta) más estado_codigo calculado.
Una base de una versión anterior se archiva (se renombra, no se borra) y se empieza una nueva:
eran otros canales con otros campos y no se pueden mezclar.
"""
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / 'database' / 'bloodtek_cache.sqlite3'
LOCK = RLock()
_VERSION = 0  # sube SOLO cuando entran lecturas nuevas; la caché de análisis lo compara
COLUMNAS_ANALISIS = 'fuente_id,fecha_utc,glucosa,bacterias,estado_codigo,alerta'
COLUMNAS_LECTURA = ('glucosa', 'bacterias', 'estado_glucosa_codigo', 'estado_bacterias_codigo', 'alerta', 'estado_codigo')
VERSION_ESQUEMA = 2  # PRAGMA user_version. 1 o menos = canales y campos anteriores (se archiva)
DESCRIPCIONES = (('arduino', 'Arduino Uno físico: USB -> puente Python -> canal 1'),  # se reescriben al arrancar
                 ('wokwi', 'Wokwi: ESP32 simulado con Wi-Fi -> canal 2'))


class MigracionError(RuntimeError):  # la base vieja no se pudo archivar y quedó exactamente como estaba
    pass


def version():
    # número que cambia únicamente cuando ThingSpeak trajo lecturas que no estaban en SQLite
    return _VERSION


@contextmanager
def _conn():
    c = sqlite3.connect(DB, timeout=10)
    try:
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        c.execute('PRAGMA busy_timeout=10000')
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def _esquema():
    return (ROOT/'database'/'schema.sql').read_text(encoding='utf-8')


def _columnas(c, tabla):  # [] si la tabla no existe
    return [r[1] for r in c.execute('PRAGMA table_info("{}")'.format(tabla))]


def asegurar_esquema(ruta=None):
    """Crea la base con el esquema actual. Si existe una de una versión anterior, la renombra como
    <nombre>_v<N>_archivada_<fecha>.sqlite3 (no se borra nada) y crea una nueva.
    Devuelve {'archivada': ruta o None}. Lanza MigracionError si no se pudo renombrar."""
    ruta = Path(ruta or DB)
    c = sqlite3.connect(str(ruta), timeout=10)
    try:
        version_actual = c.execute('PRAGMA user_version').fetchone()[0]
        columnas = _columnas(c, 'lecturas')
    finally:
        c.close()
    if version_actual >= VERSION_ESQUEMA:  # ya está al día: correrla otra vez no hace nada
        return {'archivada': None}
    archivada = None
    if columnas:  # base de una versión anterior con su tabla de lecturas
        archivada = ruta.with_name('{}_v{}_archivada_{}.sqlite3'.format(
            ruta.stem, version_actual, datetime.now().strftime('%Y%m%d_%H%M%S')))
        try:
            os.replace(str(ruta), str(archivada))
        except OSError as error:
            raise MigracionError('No se pudo archivar la base anterior {} ({}). ¿Hay otro inicio.py abierto? '
                                 'Ciérralo y vuelve a arrancar. No se cambió nada.'.format(ruta.name, error)) from error
    c = sqlite3.connect(str(ruta), timeout=10)
    try:
        c.executescript(_esquema())
        c.execute('PRAGMA user_version={}'.format(VERSION_ESQUEMA))
        c.commit()
    finally:
        c.close()
    return {'archivada': str(archivada) if archivada else None}


def iniciar():
    DB.parent.mkdir(parents=True, exist_ok=True)
    with LOCK:  # NUEVO
        resultado = asegurar_esquema(DB)  # lanza MigracionError si la base vieja no se pudo archivar
        with _conn() as c:  # NUEVO
            c.executescript(_esquema())
            for id_, desc in DESCRIPCIONES:  # NUEVO: lista con nombre
                c.execute('INSERT OR IGNORE INTO fuentes(id,descripcion) VALUES(?,?)', (id_,desc))
                c.execute('UPDATE fuentes SET descripcion=? WHERE id=?', (desc, id_))
            c.commit()
    return resultado  # NUEVO


def actualizar_canal(fuente, channel):
    with LOCK, _conn() as c:
        c.execute('UPDATE fuentes SET channel_id=? WHERE id=?', (int(channel),fuente))
        c.commit()


def _fecha(texto):  # NUEVO
    return datetime.fromisoformat(texto.replace('Z', '+00:00'))  # NUEVO


def agregar_lecturas(fuente, lecturas):
    global _VERSION  # NUEVO
    lecturas = list(lecturas)  # NUEVO
    if not lecturas:  # NUEVO
        return {'nuevas': 0, 'serie': None, 'reiniciado': False}  # NUEVO
    with LOCK, _conn() as c:
        # NUEVO: canal reiniciado («Clear Channel»): ThingSpeak vuelve a numerar desde 1. Si la ultima entrada
        # NUEVO: recibida tiene un entry_id MENOR que el mayor guardado de la serie actual y una fecha MAS NUEVA,
        # NUEVO: el canal se vacio: se abre una serie nueva y las lecturas nuevas se guardan (antes se
        # NUEVO: descartaban como duplicadas: hallazgo M4 de la auditoria).
        actual = c.execute('SELECT serie, MAX(entry_id) AS max_entry, MAX(fecha_utc) AS max_fecha FROM lecturas '  # NUEVO
                           'WHERE fuente_id=? AND serie=(SELECT COALESCE(MAX(serie),0) FROM lecturas WHERE fuente_id=?)',  # NUEVO
                           (fuente, fuente)).fetchone()  # NUEVO
        serie = actual['serie'] or 0  # NUEVO
        ultima = max(lecturas, key=lambda d: (_fecha(d['fecha_utc']), d['entry_id']))  # NUEVO: la mas nueva por fecha
        reiniciado = (actual['max_entry'] is not None and ultima['entry_id'] < actual['max_entry']  # NUEVO
                      and _fecha(ultima['fecha_utc']) > _fecha(actual['max_fecha']))  # NUEVO
        if reiniciado:  # NUEVO
            serie += 1  # NUEVO
        antes = c.total_changes  # NUEVO: INSERT OR IGNORE no cuenta los duplicados
        for d in lecturas:
            c.execute('INSERT OR IGNORE INTO lecturas(fuente_id,serie,entry_id,fecha_utc,{}) '
                      'VALUES(?,?,?,?,?,?,?,?,?,?)'.format(','.join(COLUMNAS_LECTURA)),
                      (fuente, serie, d['entry_id'], d['fecha_utc'], *(d[k] for k in COLUMNAS_LECTURA)))
        nuevas = c.total_changes - antes  # NUEVO
        if reiniciado:  # NUEVO: en la misma transaccion que las lecturas
            c.execute('INSERT INTO eventos(fecha_utc,fuente_id,nivel,detalle) VALUES(?,?,?,?)', (  # NUEVO
                datetime.now(timezone.utc).isoformat(timespec='seconds'), fuente, 'AVISO',  # NUEVO
                'Canal reiniciado: ThingSpeak volvio a numerar (ultima entrada #{} y antes llegaba a #{}). '  # NUEVO
                'Las lecturas nuevas se guardan como serie {}.'.format(ultima['entry_id'], actual['max_entry'], serie)))  # NUEVO
        c.commit()
        if nuevas > 0:  # NUEVO: hubo filas nuevas => invalida la cache de analisis
            _VERSION += 1  # NUEVO
    return {'nuevas': nuevas, 'serie': serie, 'reiniciado': reiniciado}  # NUEVO


def agregar_evento(fuente, nivel, detalle):
    if fuente not in ('arduino','wokwi'): fuente = None
    stamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
    with LOCK, _conn() as c:
        c.execute('INSERT INTO eventos(fecha_utc,fuente_id,nivel,detalle) VALUES(?,?,?,?)',
                  (stamp, fuente,nivel,detalle[:400]))
        c.commit()


def historico(fuente=None, limite=100):
    limite = max(1,min(1000,int(limite)))
    with LOCK, _conn() as c:
        # NUEVO: orden por fecha (antes por id de insercion: al recuperar historico se mezclaban las horas)
        if fuente in ('arduino','wokwi'):
            rows = c.execute('SELECT * FROM lecturas WHERE fuente_id=? ORDER BY fecha_utc DESC, id DESC LIMIT ?', (fuente, limite))  # NUEVO: fecha_utc
        else:
            rows = c.execute('SELECT * FROM lecturas ORDER BY fecha_utc DESC, id DESC LIMIT ?', (limite,))  # NUEVO: fecha_utc
        return [dict(r) for r in rows]


def eventos(limite=60):
    with LOCK, _conn() as c:
        return [dict(r) for r in c.execute('SELECT * FROM eventos ORDER BY id DESC LIMIT ?', (min(100,limite),))]


def lecturas_analisis(fuente='todas', limite=1000):  # NUEVO
    # NUEVO: ultimas `limite` lecturas POR FUENTE en orden cronologico, solo con las columnas del
    # NUEVO: analisis. Usa el indice (fuente_id, fecha_utc) y solo lee las columnas que necesita.
    limite = max(1, min(5000, int(limite)))  # NUEVO
    fuentes = (fuente,) if fuente in ('arduino', 'wokwi') else ('arduino', 'wokwi')  # NUEVO
    filas = []  # NUEVO
    with LOCK, _conn() as c:  # NUEVO
        for f in fuentes:  # NUEVO
            rows = c.execute('SELECT ' + COLUMNAS_ANALISIS + ' FROM lecturas WHERE fuente_id=? '  # NUEVO
                             'ORDER BY fecha_utc DESC LIMIT ?', (f, limite)).fetchall()  # NUEVO
            filas.extend(dict(r) for r in reversed(rows))  # NUEVO: de antigua a reciente
    return filas  # NUEVO


def contar_por_fuente():  # NUEVO: usado por /api/salud y la pestana Exportar
    with LOCK, _conn() as c:  # NUEVO
        return {r['fuente_id']: r['total'] for r in  # NUEVO
                c.execute('SELECT fuente_id, COUNT(*) AS total FROM lecturas GROUP BY fuente_id')}  # NUEVO
