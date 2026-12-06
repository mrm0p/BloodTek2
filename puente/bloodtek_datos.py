"""BloodTek: formato JSON, umbrales y archivos locales (estado.json e historial.csv).

ARCHIVO MOVIDO Y ACTUALIZADO (5-dic-2026, cierre del proyecto). Antes estaba en
herramientas/bloodtek_datos.py (guardado en _archivo/). Cambios: se quitó «zumbador», las claves
«estado»/«led» pasan a «estado_general»/«led_activo», se agregaron «alerta» y «pulsaciones», y los
campos de ThingSpeak son ahora field1-field5 (ver campos_thingspeak()).

Lo usan el puente USB (puente/puente_usb_thingspeak.py), el simulador (simulacion/simulador.py)
y las pruebas, así todos leen, validan y guardan las lecturas igual.
Solo usa la biblioteca estándar de Python (no hay que instalar nada).

Los dos dispositivos mandan UN OBJETO JSON POR LÍNEA (terminada en \\r\\n), por ejemplo:
  {"dispositivo":"bloodtek-uno","seq":12,"t_s":360,"glucosa":213,"bacterias":16,
   "estado_glucosa":"alto","estado_bacterias":"normal","alerta":true,"estado_general":"critico",
   "led_activo":"rojo","encendido":true,"pulsaciones":0}
Las líneas que NO empiezan por «{» son avisos de texto ([INFO], [WARN], [ERROR]) y no se validan.

Archivos que se guardan en el PC:
  - estado.json: última lectura válida y contadores. Se reescribe entero con escritura atómica
    (temporal + renombrar), así nunca queda a medias aunque se corte la luz.
  - historial.csv: una fila por lectura válida; siempre se agrega al final.
"""
import contextlib
import csv
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

# ------------------------------------------------------------------ rangos y umbrales
# Los MISMOS que firmware_uno/include/bloodtek_comun.h (Uno y ESP32). Si cambias uno aquí, cámbialo
# también allí: tests/test_sistema.py lee la cabecera C++ y comprueba que coinciden.
GLUCOSA_MIN, GLUCOSA_MAX = 40, 250        # mg/dL: potenciómetro al mínimo y al máximo
BACTERIAS_MIN, BACTERIAS_MAX = 0, 100     # %
ADC_MAX_UNO = 1023                        # ADC del Uno (10 bits); el ESP32 divide su lectura de 12 bits entre 4
GLU_MIN_NORMAL = 70                       # glucosa < 70 mg/dL  -> "bajo"
GLU_MAX_NORMAL = 140                      # glucosa > 140 mg/dL -> "alto"   (70 y 140 todavía son "normal")
BAC_ALTO = 40                             # bacterias >= 40 %   -> "alto"   (las bacterias nunca son "bajo")
GLU_MIN_ALERTA, GLU_MAX_ALERTA, BAC_CRITICO = 60, 180, 70   # fuera de estos límites el estado es "critico"
ENVIO_SEG = 30                            # los dos dispositivos mandan una línea cada 30 s
SEQ_MAX = 4294967295                      # unsigned long del Arduino
T_S_MAX = 4294967                         # millis()/1000 justo antes de dar la vuelta (49,7 días)
PULSACIONES_MAX = 4294967295              # unsigned int: 65535 en el Uno, más en el ESP32

DISPOSITIVOS = ('bloodtek-uno', 'bloodtek-wokwi', 'bloodtek-sim')
NIVELES = ('bajo', 'normal', 'alto')                    # la posición es el código de field3 y field4
ESTADOS = ('normal', 'alerta', 'critico', 'apagado')    # estado general (decide el LED)
LEDS = ('ninguno', 'verde', 'amarillo', 'rojo')         # LED encendido
LED_DE_ESTADO = {'normal': 'verde', 'alerta': 'amarillo', 'critico': 'rojo', 'apagado': 'ninguno'}

# Claves del JSON en el mismo orden en que las escriben los dos firmwares, con el tipo de cada una
CLAVES = {'dispositivo': str, 'seq': int, 't_s': int, 'glucosa': int, 'bacterias': int,
          'estado_glucosa': str, 'estado_bacterias': str, 'alerta': bool, 'estado_general': str,
          'led_activo': str, 'encendido': bool, 'pulsaciones': int}
CLAVES_BOOL = tuple(clave for clave, tipo in CLAVES.items() if tipo is bool)
CLAVES_INT = tuple(clave for clave, tipo in CLAVES.items() if tipo is int)
NOMBRE_TIPO = {str: 'un texto', int: 'un número entero', bool: 'true o false'}
LARGO_MAXIMO = 400   # una línea mide unos 250 caracteres; más larga = ruido en el puerto
COLUMNAS_CSV = ['recibido_utc'] + list(CLAVES)


# ------------------------------------------------------------------ conversión y clasificación (igual que la cabecera C++)
def mapear(x, in_min, in_max, out_min, out_max):
    """map() de Arduino con enteros: da exactamente los mismos valores que la placa
    (por ejemplo, ADC 147 -> 70 mg/dL y ADC 146 -> 69 mg/dL)."""
    return (x - in_min) * (out_max - out_min) // (in_max - in_min) + out_min


def glucosa_desde_adc(adc10):
    return mapear(min(ADC_MAX_UNO, max(0, adc10)), 0, ADC_MAX_UNO, GLUCOSA_MIN, GLUCOSA_MAX)


def bacterias_desde_adc(adc10):
    return mapear(min(ADC_MAX_UNO, max(0, adc10)), 0, ADC_MAX_UNO, BACTERIAS_MIN, BACTERIAS_MAX)


def nivel_glucosa(glucosa):
    if glucosa < GLU_MIN_NORMAL:
        return 'bajo'
    return 'alto' if glucosa > GLU_MAX_NORMAL else 'normal'


def nivel_bacterias(bacterias):
    return 'alto' if bacterias >= BAC_ALTO else 'normal'


def estado_general(glucosa, bacterias):
    """Estado del equipo encendido: la misma regla que estadoGeneral() de la cabecera C++."""
    if GLU_MIN_NORMAL <= glucosa <= GLU_MAX_NORMAL and bacterias < BAC_ALTO:
        return 'normal'
    if GLU_MIN_ALERTA <= glucosa <= GLU_MAX_ALERTA and bacterias < BAC_CRITICO:
        return 'alerta'
    return 'critico'


def hay_alerta(glucosa, bacterias, encendido):
    """Alerta = equipo encendido y alguna variable fuera de lo normal (igual que hayAlerta() en C++)."""
    return encendido and (nivel_glucosa(glucosa) != 'normal' or nivel_bacterias(bacterias) != 'normal')


def construir_lectura(dispositivo, seq, t_s, glucosa, bacterias, encendido, pulsaciones=0):
    """Arma el mismo objeto que escriben los firmwares (el simulador lo usa para no inventar otro formato)."""
    estado = estado_general(glucosa, bacterias) if encendido else 'apagado'
    return {'dispositivo': dispositivo, 'seq': seq, 't_s': t_s, 'glucosa': glucosa, 'bacterias': bacterias,
            'estado_glucosa': nivel_glucosa(glucosa), 'estado_bacterias': nivel_bacterias(bacterias),
            'alerta': hay_alerta(glucosa, bacterias, encendido), 'estado_general': estado,
            'led_activo': LED_DE_ESTADO[estado], 'encendido': encendido, 'pulsaciones': pulsaciones}


def a_linea_json(lectura):
    """Una lectura como la escriben los firmwares: sin espacios y en una sola línea."""
    return json.dumps(lectura, separators=(',', ':'), ensure_ascii=False)


def campos_thingspeak(lectura):
    """Lectura validada -> los 5 campos del canal (los mismos que envía el ESP32):
    field1 glucosa, field2 bacterias, field3 estado_glucosa (0 bajo / 1 normal / 2 alto),
    field4 estado_bacterias (mismo código) y field5 alerta (0/1)."""
    return {'field1': lectura['glucosa'], 'field2': lectura['bacterias'],
            'field3': NIVELES.index(lectura['estado_glucosa']),
            'field4': NIVELES.index(lectura['estado_bacterias']),
            'field5': int(lectura['alerta'])}


# ------------------------------------------------------------------ validación
def validar_lectura(obj):
    """Devuelve una copia limpia de la lectura (solo las claves conocidas, en orden) o lanza
    ValueError con el motivo. Revisa claves, tipos, rangos y que los textos coincidan con los números."""
    if not isinstance(obj, dict):
        raise ValueError('el JSON no es un objeto {...}')
    faltan = [clave for clave in CLAVES if clave not in obj]
    if faltan:
        raise ValueError('faltan claves: ' + ', '.join(faltan))
    for clave, tipo in CLAVES.items():
        # type() y no isinstance(): en Python True también es un int, y "glucosa":true no debe valer 1
        if type(obj[clave]) is not tipo:
            raise ValueError('{} debe ser {} (llegó {!r})'.format(clave, NOMBRE_TIPO[tipo], obj[clave]))
    glucosa, bacterias, encendido = obj['glucosa'], obj['bacterias'], obj['encendido']
    if obj['dispositivo'] not in DISPOSITIVOS:
        raise ValueError('dispositivo desconocido: {!r}'.format(obj['dispositivo']))
    if not (1 <= obj['seq'] <= SEQ_MAX and 0 <= obj['t_s'] <= T_S_MAX):
        raise ValueError('seq o t_s fuera de rango (seq={}, t_s={})'.format(obj['seq'], obj['t_s']))
    if not 0 <= obj['pulsaciones'] <= PULSACIONES_MAX:
        raise ValueError('pulsaciones fuera de rango: {}'.format(obj['pulsaciones']))
    if not GLUCOSA_MIN <= glucosa <= GLUCOSA_MAX:
        raise ValueError('glucosa fuera de rango ({}-{} mg/dL): {}'.format(GLUCOSA_MIN, GLUCOSA_MAX, glucosa))
    if not BACTERIAS_MIN <= bacterias <= BACTERIAS_MAX:
        raise ValueError('bacterias fuera de rango ({}-{} %): {}'.format(BACTERIAS_MIN, BACTERIAS_MAX, bacterias))
    for clave, permitidos in (('estado_glucosa', NIVELES), ('estado_bacterias', NIVELES),
                              ('estado_general', ESTADOS), ('led_activo', LEDS)):
        if obj[clave] not in permitidos:
            raise ValueError('{} no válido: {!r} (se esperaba {})'.format(clave, obj[clave], '/'.join(permitidos)))
    # Coherencia: un JSON bien formado pero con un dígito cambiado por ruido en el cable no debe pasar
    if obj['estado_glucosa'] != nivel_glucosa(glucosa):
        raise ValueError('estado_glucosa {!r} no corresponde a glucosa={}'.format(obj['estado_glucosa'], glucosa))
    if obj['estado_bacterias'] != nivel_bacterias(bacterias):
        raise ValueError('estado_bacterias {!r} no corresponde a bacterias={}'.format(obj['estado_bacterias'], bacterias))
    if obj['alerta'] != hay_alerta(glucosa, bacterias, encendido):
        raise ValueError('alerta={} no corresponde a los valores'.format(str(obj['alerta']).lower()))
    esperado = estado_general(glucosa, bacterias) if encendido else 'apagado'
    if obj['estado_general'] != esperado:
        raise ValueError('estado_general {!r} no coincide con los valores (debería ser {!r})'.format(obj['estado_general'], esperado))
    if obj['led_activo'] != LED_DE_ESTADO[esperado]:
        raise ValueError('led_activo {!r} no coincide con el estado {!r}'.format(obj['led_activo'], esperado))
    return {clave: obj[clave] for clave in CLAVES}


def interpretar_linea(texto):
    """None si la línea no es de datos (no empieza por «{»). Si lo es, la lectura validada.
    Lanza ValueError si empieza por «{» pero está cortada, mal formada o fuera de rango."""
    texto = texto.strip()
    if not texto.startswith('{'):
        return None
    if len(texto) > LARGO_MAXIMO:
        raise ValueError('línea demasiado larga ({} caracteres): ruido en el puerto'.format(len(texto)))
    try:
        obj = json.loads(texto)
    except json.JSONDecodeError as exc:
        # Lo normal: la línea llegó cortada (cable movido, Arduino reiniciado) o la velocidad no es 9600
        raise ValueError('JSON cortado o mal formado ({}, columna {})'.format(exc.msg, exc.colno)) from None
    return validar_lectura(obj)


# ------------------------------------------------------------------ archivos
def ahora_utc():
    """Hora del PC en UTC (el Arduino no tiene reloj: solo sabe los segundos desde que arrancó)."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def _sello():
    return datetime.now().strftime('%Y%m%d-%H%M%S')


def guardar_json_atomico(ruta, datos):
    """Escribe en un temporal de la misma carpeta y lo renombra encima del archivo: si el programa
    se corta a mitad, queda el archivo viejo o el nuevo, pero nunca uno a medias (eso sería un JSON roto)."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd, temporal = tempfile.mkstemp(prefix=ruta.name + '.', suffix='.tmp', dir=str(ruta.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(datos, f, ensure_ascii=False, indent=2)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())            # que los bytes estén en el disco antes de renombrar
        os.replace(temporal, str(ruta))     # renombrar en la misma carpeta es atómico (Linux y Windows)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporal)
        raise


def cargar_json_seguro(ruta):
    """Devuelve (datos, aviso). Si el archivo no existe: ({}, None). Si está dañado se aparta como
    <nombre>.corrupto-<fecha> (no se borra: sirve para ver qué pasó) y se empieza de cero."""
    ruta = Path(ruta)
    try:
        crudo = ruta.read_bytes()
    except FileNotFoundError:
        return {}, None
    except OSError as exc:
        return {}, 'no se pudo leer {} ({}); se empieza de cero'.format(ruta.name, exc)
    try:
        datos = json.loads(crudo.decode('utf-8-sig'))
        if not isinstance(datos, dict):
            raise ValueError('no es un objeto JSON')
    except ValueError as exc:               # JSONDecodeError y UnicodeDecodeError son ValueError
        apartado = ruta.with_name('{}.corrupto-{}'.format(ruta.name, _sello()))
        try:
            os.replace(str(ruta), str(apartado))
            donde = 'se apartó como ' + apartado.name
        except OSError:
            donde = 'no se pudo apartar'
        return {}, '{} estaba dañado ({}); {} y se empieza de cero'.format(ruta.name, str(exc)[:80], donde)
    return datos, None


class EstadoLocal:
    """estado.json: la última lectura válida (con el formato JSON de los firmwares), el último descarte,
    el último envío a ThingSpeak y unos contadores. Se reescribe entero cada vez (atómico)."""

    def __init__(self, ruta, programa, avisar=print):
        self.ruta, self.avisar, self.fallando = Path(ruta), avisar, False
        anterior, aviso = cargar_json_seguro(self.ruta)
        if aviso:
            avisar(aviso)
        contadores = anterior.get('contadores')
        # Los contadores siguen sumando entre ejecuciones; un valor raro se toma como 0
        contadores = {k: v for k, v in contadores.items() if type(v) is int and v >= 0} if isinstance(contadores, dict) else {}
        ultima = anterior.get('ultima_lectura')
        try:
            ultima = validar_lectura(ultima)   # una lectura vieja de otro formato no se arrastra
        except ValueError:
            ultima = None
        envio = anterior.get('ultimo_envio_thingspeak')
        self.datos = {'version': 2, 'programa': programa, 'actualizado_utc': None,
                      'ultima_lectura': ultima,
                      'ultima_lectura_recibida_utc': anterior.get('ultima_lectura_recibida_utc') if ultima else None,
                      'ultimo_descarte': None,
                      'ultimo_envio_thingspeak': envio if isinstance(envio, dict) else None,
                      'contadores': contadores}

    def contar(self, nombre, cuanto=1):
        self.datos['contadores'][nombre] = self.datos['contadores'].get(nombre, 0) + cuanto

    def lectura_valida(self, lectura, recibido_utc):
        self.datos['ultima_lectura'] = dict(lectura)
        self.datos['ultima_lectura_recibida_utc'] = recibido_utc
        self.contar('lecturas_validas')

    def descartada(self, motivo, recibido_utc):
        self.datos['ultimo_descarte'] = {'recibido_utc': recibido_utc, 'motivo': motivo[:200]}
        self.contar('lineas_descartadas')

    def guardar(self):
        """True si se guardó. Si falla (disco lleno, carpeta sin permiso, archivo bloqueado) avisa una vez
        y el programa sigue: la próxima lectura lo vuelve a intentar."""
        self.datos['actualizado_utc'] = ahora_utc()
        try:
            guardar_json_atomico(self.ruta, self.datos)
        except OSError as exc:
            if not self.fallando:
                self.avisar('no se pudo guardar {} ({}); se reintenta con la próxima lectura'.format(self.ruta.name, exc))
            self.fallando = True
            return False
        if self.fallando:
            self.avisar('{} se vuelve a guardar bien'.format(self.ruta.name))
        self.fallando = False
        return True


class Historial:
    """historial.csv: una fila por lectura válida, siempre agregando al final (nunca se reescribe).
    Si no existe se crea con cabecera. Si está bloqueado (por ejemplo abierto en Excel en Windows) las
    filas esperan en memoria y se escriben en cuanto se pueda, sin perder ninguna."""
    MAX_PENDIENTES = 5000   # unas 40 horas de lecturas cada 30 s

    def __init__(self, ruta, avisar=print):
        self.ruta, self.avisar = Path(ruta), avisar
        self.pendientes, self.revisado, self.bloqueado = [], False, False

    def agregar(self, lectura, recibido_utc):
        fila = dict(lectura, recibido_utc=recibido_utc)
        for clave in CLAVES_BOOL:
            fila[clave] = int(lectura[clave])   # 0/1: Excel y los gráficos lo entienden mejor que true/false
        self.pendientes.append(fila)
        if len(self.pendientes) > self.MAX_PENDIENTES:
            del self.pendientes[0]
            self.avisar('demasiadas filas sin poder guardar: se pierde la más antigua')
        return self.vaciar()

    def vaciar(self):
        """Escribe las filas pendientes. Devuelve True si ya no queda ninguna en memoria."""
        if not self.pendientes:
            return True
        try:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            if not self.revisado:
                self._apartar_si_otras_columnas()
                self.revisado = True
            nuevo = not self.ruta.exists() or self.ruta.stat().st_size == 0
            # utf-8-sig solo al crear el archivo: Excel necesita el BOM al principio para ver bien el texto
            with open(self.ruta, 'a', encoding='utf-8-sig' if nuevo else 'utf-8', newline='') as f:
                escritor = csv.DictWriter(f, fieldnames=COLUMNAS_CSV, extrasaction='ignore')
                if nuevo:
                    escritor.writeheader()
                escritor.writerows(self.pendientes)
        except OSError as exc:
            if not self.bloqueado:
                self.avisar('no se pudo escribir {} ({}). ¿Está abierto en Excel? Las lecturas esperan en memoria '
                            'y se guardan en cuanto se cierre.'.format(self.ruta.name, exc))
            self.bloqueado = True
            return False
        if self.bloqueado:
            self.avisar('{} desbloqueado: se guardaron {} lecturas pendientes'.format(self.ruta.name, len(self.pendientes)))
        self.pendientes.clear()
        self.bloqueado = False
        return True

    def _apartar_si_otras_columnas(self):
        """Un historial de otra versión (otras columnas) no se mezcla con el nuevo: se aparta."""
        try:
            with open(self.ruta, encoding='utf-8-sig', errors='replace', newline='') as f:
                primera = f.readline().strip()
        except FileNotFoundError:
            return
        if primera and primera != ','.join(COLUMNAS_CSV):
            apartado = self.ruta.with_name('{}_antiguo_{}{}'.format(self.ruta.stem, _sello(), self.ruta.suffix))
            os.replace(str(self.ruta), str(apartado))
            self.avisar('{} tenía otras columnas: se apartó como {} y se empieza uno nuevo'.format(self.ruta.name, apartado.name))


def fila_a_lectura(fila):
    """Fila de historial.csv -> lectura validada (ValueError si la fila está incompleta o dañada)."""
    try:
        datetime.fromisoformat(fila['recibido_utc'].replace('Z', '+00:00'))
        obj = {clave: fila[clave] for clave in CLAVES}
        for clave in CLAVES_INT:
            obj[clave] = int(obj[clave])
        for clave in CLAVES_BOOL:
            if obj[clave] not in ('0', '1'):
                raise ValueError(clave)
            obj[clave] = obj[clave] == '1'
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ValueError('fila incompleta o mal escrita') from None
    return validar_lectura(obj)


def exportar_csv(origen, destino):
    """Copia las filas válidas de historial.csv a un CSV nuevo (comas y UTF-8 con BOM). La copia se
    puede abrir en Excel sin bloquear el historial, que el puente sigue llenando.
    Devuelve (filas copiadas, filas dañadas omitidas). Lanza FileNotFoundError si no hay historial,
    ValueError si sus columnas no son las esperadas y OSError si no se puede escribir el destino."""
    origen, destino = Path(origen), Path(destino)
    with open(origen, encoding='utf-8-sig', errors='replace', newline='') as f:
        lector = csv.DictReader(f)
        if lector.fieldnames != COLUMNAS_CSV:
            raise ValueError('{} no tiene las columnas esperadas'.format(origen.name))
        buenas, malas = [], 0
        for fila in lector:
            try:
                fila_a_lectura(fila)
                buenas.append(fila)
            except ValueError:
                malas += 1
    destino.parent.mkdir(parents=True, exist_ok=True)
    fd, temporal = tempfile.mkstemp(prefix=destino.name + '.', suffix='.tmp', dir=str(destino.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8-sig', newline='') as f:
            escritor = csv.DictWriter(f, fieldnames=COLUMNAS_CSV, extrasaction='ignore')
            escritor.writeheader()
            escritor.writerows(buenas)
        os.replace(temporal, str(destino))
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporal)
        raise
    return len(buenas), malas
