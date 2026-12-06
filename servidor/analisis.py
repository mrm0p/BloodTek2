# NUEVO: ARCHIVO NUEVO COMPLETO (todas sus lineas son nuevas).
"""Analisis estadistico de las lecturas BloodTek (simulacion con potenciometros).

OPTIMIZACION DE RECURSOS
- Solo libreria estandar (statistics, math, json, hashlib, threading): nada de numpy/pandas,
  que ocupan decenas de MB y tardan segundos en importarse en un PC de laboratorio.
- Cada funcion recorre la lista de lecturas una vez (O(n)) y trabaja con enteros.
- Compatible con Python 3.9: la regresion y la correlacion se calculan a mano porque
  statistics.linear_regression() y statistics.correlation() solo existen desde 3.10.
- CacheJSON guarda la respuesta YA SERIALIZADA (bytes). Mientras ThingSpeak no traiga lecturas
  nuevas (almacen.version() no cambia) se devuelve tal cual: sin SQL, sin calculos, sin json.dumps.

Escala educativa: no son mediciones medicas.
"""
import hashlib
import json
import math
import statistics
import threading
from collections import Counter
from datetime import datetime

NOMBRES_ESTADO = ('NORMAL', 'ALERTA', 'CRITICO')   # indice = estado_codigo (5-dic: sin APAGADO; apagado no publica)
TOPE_SEG = 135             # = caducidad_seg: un hueco mayor significa "equipo sin publicar"
# NUEVO: 135 s (antes 105) como la caducidad por defecto (M2). inicio.py lo iguala a la caducidad configurada.
INTERVALO_TIPICO_SEG = 30  # Arduino y Wokwi publican cada 30 s
ESCALAS = {                # (minimo, maximo, ancho de cubeta) de cada variable
    'glucosa': (40, 250, 10),
    'bacterias': (0, 100, 10),
}  # NUEVO: solo hay 2 potenciometros: glucosa (A0 / GPIO34) y bacterias (A1 / GPIO35)


# ---------------------------------------------------------------- utilidades
def activas(lecturas):
    """Lecturas del monitor ENCENDIDO.

    ACTUALIZADO 5-dic: con el boton en APAGADO los equipos ya no publican en ThingSpeak (el Uno lo
    guarda solo en el PC y el ESP32 no envia), asi que todas las lecturas del canal son activas."""
    return list(lecturas)


def _epoch(fecha_utc):
    """'2026-12-01T23:01:35Z' -> segundos desde 1970 (float)."""
    return datetime.fromisoformat(fecha_utc.replace('Z', '+00:00')).timestamp()


# ---------------------------------------------------------------- 1. estadisticas
def resumen_variable(valores):
    """Media, mediana, minimo, maximo y desviacion estandar MUESTRAL de una lista de numeros."""
    n = len(valores)
    if not n:
        return {'n': 0, 'media': None, 'mediana': None, 'minimo': None,
                'maximo': None, 'desviacion': None}
    return {
        'n': n,
        'media': round(statistics.fmean(valores), 2),       # fmean: mas rapida que mean()
        'mediana': statistics.median(valores),
        'minimo': min(valores),
        'maximo': max(valores),
        'desviacion': round(statistics.stdev(valores), 2) if n > 1 else 0.0,
    }


def tiempo_por_estado(lecturas, tope_seg=None):  # NUEVO: None = TOPE_SEG vigente (no el del arranque)
    """Porcentaje del TIEMPO que los equipos pasaron en NORMAL / ALERTA / CRITICO.

    Cada lectura "dura" hasta la siguiente lectura de LA MISMA fuente, con un tope de
    `tope_seg`: si el Arduino estuvo 10 minutos sin publicar, ese hueco no se atribuye a
    ningun estado. La ultima lectura de cada fuente dura un intervalo tipico (30 s).
    Con envios regulares cada 30 s coincide con el porcentaje de lecturas."""
    tope_seg = TOPE_SEG if tope_seg is None else tope_seg  # NUEVO
    segundos = [0.0] * len(NOMBRES_ESTADO)
    cuentas = [0] * len(NOMBRES_ESTADO)
    por_fuente = {}
    for l in lecturas:
        por_fuente.setdefault(l['fuente_id'], []).append(l)
    for filas in por_fuente.values():
        filas.sort(key=lambda l: l['fecha_utc'])   # ISO 8601 en UTC: orden de texto = orden temporal
        tiempos = [_epoch(l['fecha_utc']) for l in filas]   # se convierte UNA vez por lectura
        for i, l in enumerate(filas):
            dur = tiempos[i + 1] - tiempos[i] if i + 1 < len(filas) else INTERVALO_TIPICO_SEG
            codigo = l['estado_codigo']
            segundos[codigo] += min(max(dur, 0.0), tope_seg)
            cuentas[codigo] += 1
    total = sum(segundos)
    return {nombre: {'lecturas': cuentas[i],
                     'segundos': round(segundos[i]),
                     'porcentaje': round(100 * segundos[i] / total, 1) if total else 0.0}
            for i, nombre in enumerate(NOMBRES_ESTADO)}


def estadisticas(lecturas):
    """KPIs de una lista de lecturas: estadisticos de cada variable + % de tiempo por estado."""
    act = activas(lecturas)
    fechas = [l['fecha_utc'] for l in lecturas]
    return {
        'lecturas': len(lecturas),
        'lecturas_activas': len(act),
        'glucosa': resumen_variable([l['glucosa'] for l in act]),
        'bacterias': resumen_variable([l['bacterias'] for l in act]),
        'estados': tiempo_por_estado(lecturas),
        'desde': min(fechas) if fechas else None,
        'hasta': max(fechas) if fechas else None,
    }


# ---------------------------------------------------------------- 2. histogramas
def histograma(valores, minimo, maximo, ancho):
    """Cuenta cuantos valores caen en cada cubeta [a, a+ancho).

    La ultima cubeta incluye el maximo (glucosa 240-250 contiene el 250).
    Un solo recorrido O(n) con una lista de contadores: sin ordenar ni crear sublistas."""
    cubetas = math.ceil((maximo - minimo) / ancho)
    frecuencias = [0] * cubetas
    fuera = 0
    for v in valores:
        if v < minimo or v > maximo:
            fuera += 1
            continue
        frecuencias[min(int((v - minimo) // ancho), cubetas - 1)] += 1
    etiquetas = ['{}-{}'.format(minimo + k * ancho, min(minimo + (k + 1) * ancho, maximo))
                 for k in range(cubetas)]
    return {'etiquetas': etiquetas, 'frecuencias': frecuencias, 'minimo': minimo,
            'maximo': maximo, 'ancho': ancho, 'total': len(valores) - fuera,
            'fuera_de_rango': fuera}


def histogramas(lecturas):
    """Histogramas de glucosa (40-250, de 10 en 10) y bacterias (0-100, de 10 en 10)."""
    act = activas(lecturas)
    resultado = {}
    for campo in ('glucosa', 'bacterias'):
        valores = [l[campo] for l in act]
        resultado[campo] = {**histograma(valores, *ESCALAS[campo]),
                            'resumen': resumen_variable(valores)}
    return resultado


# ---------------------------------------------------------------- 3. dispersion
def pares_dispersion(lecturas):
    """Pares [glucosa, bacterias]: un punto por lectura activa."""
    return [[l['glucosa'], l['bacterias']] for l in activas(lecturas)]


def agrupar_pares(pares):
    """Une pares repetidos en [glucosa, bacterias, veces].

    Un potenciometro quieto produce cientos de lecturas identicas: se envian una sola vez
    con su contador (JSON mas pequeno, menos puntos que dibujar) y la web usa el contador
    para el tamano del punto, de modo que se ve donde estuvo la perilla mas tiempo."""
    return [[x, y, n] for (x, y), n in Counter(map(tuple, pares)).items()]


def regresion_lineal(pares):
    """Recta de minimos cuadrados bacterias = pendiente * glucosa + intercepto y r de Pearson.

    Devuelve None si hay menos de 2 puntos o si toda la glucosa es igual (recta vertical)."""
    n = len(pares)
    if n < 2:
        return None
    xs = [p[0] for p in pares]
    ys = [p[1] for p in pares]
    mx = math.fsum(xs) / n          # fsum: suma sin errores de redondeo acumulados
    my = math.fsum(ys) / n
    sxx = math.fsum((x - mx) ** 2 for x in xs)
    syy = math.fsum((y - my) ** 2 for y in ys)
    sxy = math.fsum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx == 0:
        return None
    pendiente = sxy / sxx
    intercepto = my - pendiente * mx
    r = sxy / math.sqrt(sxx * syy) if syy else 0.0
    x0, x1 = min(xs), max(xs)
    return {'n': n, 'pendiente': round(pendiente, 4), 'intercepto': round(intercepto, 3),
            'r': round(r, 3), 'r2': round(r * r, 3), 'fuerza': fuerza_correlacion(r),
            'puntos': [[x0, round(pendiente * x0 + intercepto, 2)],
                       [x1, round(pendiente * x1 + intercepto, 2)]]}


def fuerza_correlacion(r):
    """Texto orientativo para |r| (escala habitual en estadistica descriptiva)."""
    a = abs(r)
    if a < 0.1:
        return 'nula'
    if a < 0.3:
        return 'debil'
    if a < 0.7:
        return 'moderada'
    return 'fuerte'


def dispersion(lecturas):
    """Puntos agrupados por fuente + linea de tendencia de todos los puntos seleccionados."""
    por_fuente = {'arduino': [], 'wokwi': []}
    for l in activas(lecturas):
        por_fuente.setdefault(l['fuente_id'], []).append([l['glucosa'], l['bacterias']])
    todos = [p for lista in por_fuente.values() for p in lista]
    return {'n': len(todos),
            'puntos': {f: agrupar_pares(p) for f, p in por_fuente.items()},
            'tendencia': regresion_lineal(todos)}


# ---------------------------------------------------------------- 4. comparativa
def series_tiempo(lecturas, tope_seg=None):  # NUEVO: None = TOPE_SEG vigente
    """Series compactas [t_ms, glucosa, bacterias] por fuente, en orden temporal.

    Se insertan puntos [t_ms, None, None] en los huecos de mas de `tope_seg` (por ejemplo, un equipo
    apagado con el boton, que no publica): asi la linea se corta en vez de unir dos momentos lejanos.
    Listas en lugar de objetos {x:.., y:..}: el JSON pesa casi la mitad."""
    tope_seg = TOPE_SEG if tope_seg is None else tope_seg  # NUEVO
    series = {'arduino': [], 'wokwi': []}
    anterior = {}
    for l in sorted(lecturas, key=lambda l: (l['fuente_id'], l['fecha_utc'])):
        f = l['fuente_id']
        t = _epoch(l['fecha_utc'])
        destino = series.setdefault(f, [])
        if f in anterior and t - anterior[f] > tope_seg:
            destino.append([int((anterior[f] + 1) * 1000), None, None])   # corte de linea
        anterior[f] = t
        destino.append([int(t * 1000), l['glucosa'], l['bacterias']])
    return series


def comparativa(lecturas):
    """Arduino (real) frente a Wokwi (simulado): series temporales + estadisticos de cada uno."""
    por_fuente = {'arduino': [], 'wokwi': []}
    for l in lecturas:
        por_fuente.setdefault(l['fuente_id'], []).append(l)
    return {'series': series_tiempo(lecturas),
            'estadisticas': {f: estadisticas(filas) for f, filas in por_fuente.items()}}


# ---------------------------------------------------------------- cache en memoria
class CacheJSON:
    """Cache de respuestas JSON ya serializadas.

    clave   = (ruta, fuente, limite), por ejemplo ('/api/histograma', 'todas', 1000)
    version = almacen.version(): solo cambia cuando ThingSpeak trae lecturas nuevas.
    Si la version no cambio se devuelven los mismos bytes y el mismo ETag (la web recibe
    un 304 sin cuerpo). Tamano acotado: se descarta la entrada mas antigua."""

    def __init__(self, max_entradas=48):
        self.max_entradas = max_entradas
        self._datos = {}             # clave -> (version, cuerpo_bytes, etag)
        self._lock = threading.Lock()
        self.aciertos = 0
        self.fallos = 0

    def obtener(self, clave, version, generar):
        """Devuelve (cuerpo_bytes, etag). Solo llama a generar() si la version cambio."""
        with self._lock:
            item = self._datos.get(clave)
            if item is not None and item[0] == version:
                self.aciertos += 1
                return item[1], item[2]
            self.fallos += 1
        datos = generar()   # fuera del candado: el calculo de una vista no bloquea a las demas
        cuerpo = json.dumps(datos, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        etag = '"{}"'.format(hashlib.sha1(cuerpo).hexdigest()[:20])
        with self._lock:
            self._datos.pop(clave, None)
            self._datos[clave] = (version, cuerpo, etag)
            while len(self._datos) > self.max_entradas:
                self._datos.pop(next(iter(self._datos)))   # la mas antigua (orden de insercion)
        return cuerpo, etag

    def estado(self):
        with self._lock:
            return {'entradas': len(self._datos), 'aciertos': self.aciertos, 'fallos': self.fallos}
