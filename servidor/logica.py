"""Dominio BloodTek del panel: valida las entradas de ThingSpeak. Escala educativa: no es una medición médica.

ACTUALIZADO (5-dic-2026, cierre del proyecto). Los dos canales publican ahora 5 campos, los mismos
para el Uno (por el puente USB) y para el ESP32 de Wokwi:
    field1 glucosa (40-250 mg/dL)          field2 bacterias (0-100 %)
    field3 estado_glucosa (0 bajo / 1 normal / 2 alto)
    field4 estado_bacterias (mismo código)  field5 alerta (0 / 1)
Los umbrales se importan de puente/bloodtek_datos.py: son los mismos del firmware y del simulador.
El estado general (NORMAL / ALERTA / CRÍTICO, el que decide el LED) no viaja a ThingSpeak: se calcula
aquí con la misma regla que el firmware. Los equipos no publican cuando están APAGADOS con el botón.
"""

from datetime import datetime, timezone

from puente import bloodtek_datos as datos


# ============================================================
# 1. CAMPOS DE THINGSPEAK Y NOMBRES
# ============================================================

CAMPOS = {
    'field1': 'glucosa',
    'field2': 'bacterias',
    'field3': 'estado_glucosa',
    'field4': 'estado_bacterias',
    'field5': 'alerta'
}

ESTADOS = ('NORMAL', 'ALERTA', 'CRITICO')        # índice = estado_codigo
LEDS = ('VERDE', 'AMARILLO', 'ROJO')             # LED encendido en cada estado


# ============================================================
# 2. VALIDACIÓN DE LECTURAS
# ============================================================

def _entero(feed, campo, minimo, maximo):
    """ThingSpeak entrega los valores como texto: se convierten a entero y se acotan."""
    raw = feed.get(campo)
    if raw is None or raw == '':
        raise ValueError('Falta ' + campo)
    if isinstance(raw, bool):
        raise ValueError('Valor booleano inesperado: ' + campo)
    texto = str(raw).strip()
    # No se aceptan decimales ni notación científica: los equipos envían enteros
    if not texto or '.' in texto or 'e' in texto.lower():
        raise ValueError('Entero inválido: ' + campo)
    try:
        numero = int(texto)
    except ValueError:
        raise ValueError('Entero inválido: ' + campo) from None
    if not minimo <= numero <= maximo:
        raise ValueError('Fuera de rango: {}={} ({}-{})'.format(campo, numero, minimo, maximo))
    return numero


def validar_lectura(feed, source):
    """Valida una entrada de ThingSpeak (field1-field5) y la devuelve lista para el panel y SQLite.
    Lanza ValueError si falta un campo, está fuera de rango o los códigos no coinciden con los valores
    (por ejemplo, una prueba manual desde el navegador con field3 equivocado)."""
    if not isinstance(feed, dict):
        raise ValueError('La lectura no es un objeto JSON')

    glucosa = _entero(feed, 'field1', datos.GLUCOSA_MIN, datos.GLUCOSA_MAX)
    bacterias = _entero(feed, 'field2', datos.BACTERIAS_MIN, datos.BACTERIAS_MAX)
    cod_glucosa = _entero(feed, 'field3', 0, len(datos.NIVELES) - 1)
    cod_bacterias = _entero(feed, 'field4', 0, len(datos.NIVELES) - 1)
    alerta = _entero(feed, 'field5', 0, 1)

    # Coherencia con los umbrales (los mismos que el firmware)
    if datos.NIVELES[cod_glucosa] != datos.nivel_glucosa(glucosa):
        raise ValueError('field3={} no corresponde a glucosa={} (debería ser {})'.format(
            cod_glucosa, glucosa, datos.NIVELES.index(datos.nivel_glucosa(glucosa))))
    if datos.NIVELES[cod_bacterias] != datos.nivel_bacterias(bacterias):
        raise ValueError('field4={} no corresponde a bacterias={} (debería ser {})'.format(
            cod_bacterias, bacterias, datos.NIVELES.index(datos.nivel_bacterias(bacterias))))
    if bool(alerta) != datos.hay_alerta(glucosa, bacterias, True):
        raise ValueError('field5={} no corresponde a los valores'.format(alerta))

    entry_id = feed.get('entry_id')
    if type(entry_id) is not int or entry_id < 1:
        raise ValueError('entry_id ausente o inválido')

    stamp = feed.get('created_at')
    try:
        dt = datetime.fromisoformat(stamp.strip().replace('Z', '+00:00'))
        if dt.tzinfo is None:
            raise ValueError()
        dt = dt.astimezone(timezone.utc)
    except (ValueError, TypeError, AttributeError):
        raise ValueError('created_at inválido') from None

    estado_codigo = datos.ESTADOS.index(datos.estado_general(glucosa, bacterias))   # 0, 1 o 2
    return {
        'glucosa': glucosa,
        'bacterias': bacterias,
        'estado_glucosa_codigo': cod_glucosa,
        'estado_bacterias_codigo': cod_bacterias,
        'estado_glucosa': datos.NIVELES[cod_glucosa],         # bajo / normal / alto
        'estado_bacterias': datos.NIVELES[cod_bacterias],
        'alerta': alerta,                                     # 0 / 1
        'estado_codigo': estado_codigo,
        'estado': ESTADOS[estado_codigo],                     # NORMAL / ALERTA / CRITICO
        'led': LEDS[estado_codigo],                           # VERDE / AMARILLO / ROJO
        'entry_id': entry_id,
        'fecha_utc': dt.isoformat().replace('+00:00', 'Z'),
        'fuente': source,
    }


# ============================================================
# 4. ESTADO DE CONEXION DE UNA FUENTE
# ============================================================

def estado_fuente(d, ahora=None, caducidad_seg=135):
    """
    Determina el estado de conexion de una fuente.

    Estados posibles:

        NO_CONFIGURADO
        NO_VERIFICABLE
        SIN_DATOS
        EN_LINEA

    Los equipos no publican cuando estan APAGADOS con el boton,
    asi que un equipo apagado se ve como SIN_DATOS.

    La conexion se considera EN_LINEA cuando existe una
    lectura reciente.
    """

    ahora = ahora or datetime.now(timezone.utc)

    ultima = d.get('ultima')

    edad = None

    # --------------------------------------------------------
    # Calcular antiguedad de la ultima lectura
    # --------------------------------------------------------

    if ultima:

        fecha = datetime.fromisoformat(
            ultima['fecha_utc'].replace('Z', '+00:00')
        )

        edad = max(
            0,
            round((ahora - fecha).total_seconds())
        )

    # --------------------------------------------------------
    # Determinar estado de conexion
    # --------------------------------------------------------

    if d.get('configurado') is False:

        conexion = 'NO_CONFIGURADO'

    elif d.get('error') and d.get('configurado'):

        conexion = 'NO_VERIFICABLE'

    elif edad is None or edad > caducidad_seg:

        conexion = 'SIN_DATOS'

    else:

        conexion = 'EN_LINEA'

    return {

        'estado_conexion': conexion,

        'edad_seg': edad

    }


# ============================================================
# 5. SELECCION AUTOMATICA DE FUENTE
# ============================================================

def elegir_fuente(
    datos,
    ahora=None,
    caducidad_seg=135,
    modo='auto'
):
    """
    Selecciona la fuente de datos que utilizara BloodTek.

    Modos disponibles:

        auto:
            Prioriza Arduino.
            Si Arduino no tiene datos actuales,
            utiliza Wokwi como respaldo.

        arduino:
            Selecciona Arduino.

        wokwi:
            Selecciona Wokwi.

    Un error de red temporal no provoca inmediatamente
    el cambio a otra fuente si la ultima lectura sigue
    dentro del periodo de caducidad.
    """

    ahora = ahora or datetime.now(timezone.utc)

    # --------------------------------------------------------
    # Enriquecer informacion de cada fuente
    # --------------------------------------------------------

    def enriquecida(fuente):

        d = datos.get(fuente, {})

        return {

            'fuente': fuente,

            **d,

            **estado_fuente(
                d,
                ahora,
                caducidad_seg
            )

        }

    a = enriquecida('arduino')

    w = enriquecida('wokwi')

    # --------------------------------------------------------
    # Seleccion manual
    # --------------------------------------------------------

    if modo == 'arduino':
        return a

    if modo == 'wokwi':
        return w

    # --------------------------------------------------------
    # Evaluar disponibilidad para seleccion automatica
    # --------------------------------------------------------

    def para_elegir(x):

        estado = x['estado_conexion']

        # Si existe un error de red, pero la ultima lectura
        # sigue vigente, se conserva temporalmente la fuente.

        if (
            estado == 'NO_VERIFICABLE'
            and x.get('ultima')
            and x.get('edad_seg') is not None
            and x['edad_seg'] <= caducidad_seg
        ):

            return 'EN_LINEA'

        return estado

    estado_a = para_elegir(a)

    estado_w = para_elegir(w)

    # --------------------------------------------------------
    # Prioridad 1: Arduino fisico
    # --------------------------------------------------------

    if estado_a == 'EN_LINEA':
        return a

    # --------------------------------------------------------
    # Prioridad 2: Wokwi
    # --------------------------------------------------------

    if estado_w == 'EN_LINEA':
        return w

    # --------------------------------------------------------
    # Ninguna fuente disponible
    # --------------------------------------------------------

    return {

        'fuente': 'ninguna',

        'estado_conexion': 'SIN_DATOS',

        'ultima': None,

        'edad_seg': None

    }