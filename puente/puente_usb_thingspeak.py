"""BloodTek: puente USB del Arduino Uno físico -> PC (datos/) -> ThingSpeak, canal 1 «BloodTek Arduino».

ARCHIVO MOVIDO Y REESCRITO (5-dic-2026, cierre del proyecto). Antes: herramientas/puente_usb_thingspeak.py
(guardado en _archivo/). Cambios: usa requests y python-dotenv, la Write API Key se lee de .env
(THINGSPEAK_KEY), se envían field1-field5 nuevos, mínimo 15 s entre envíos, reintento si el puerto
no existe o se desconecta, y se quitó todo lo del ESP-01 (descartado).

El Uno no tiene Wi-Fi: cada 30 s escribe UNA línea JSON por el cable USB. Este programa:
  1. Lee el puerto serie y procesa solo las líneas que empiezan por «{» (las demás son avisos del Uno).
  2. Valida cada línea (json.loads + claves + tipos + rangos). Una línea inválida da un [WARN] y se sigue.
  3. Guarda SIEMPRE en el PC, aunque falle la nube: datos/estado.json (atómico) y datos/historial.csv.
  4. Si hay clave en .env, la envía a ThingSpeak por HTTPS (POST, timeout 10 s, mínimo 15 s entre envíos).

Uso (desde la carpeta del proyecto; ./iniciar.sh --usb y PUENTE_USB.bat hacen lo mismo):
  python puente/puente_usb_thingspeak.py                    detecta el Arduino y empieza
  python puente/puente_usb_thingspeak.py --puerto COM3      (Windows)   /dev/ttyACM0 (Linux)
  python puente/puente_usb_thingspeak.py --listar           muestra los puertos serie
  python puente/puente_usb_thingspeak.py --sin-thingspeak   solo guarda en el PC
  python puente/puente_usb_thingspeak.py --exportar         copia el historial a un CSV nuevo
  python puente/puente_usb_thingspeak.py --stdin            lee las líneas del teclado o de una tubería
                                                            (pruebas sin Arduino; ver documentacion/PLAN_DE_PRUEBAS.md)
Cierra el Monitor Serie (Arduino IDE o PlatformIO) antes de arrancar: el puerto lo abre un solo programa.
"""
import argparse
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # bloodtek_datos.py está en esta carpeta
import bloodtek_datos as datos  # noqa: E402

try:
    import requests
except ImportError:          # el programa sigue en modo local y explica cómo instalarlo
    requests = None

RAIZ = Path(__file__).resolve().parents[1]           # carpeta del proyecto: aquí va el archivo .env
URL_THINGSPEAK = 'https://api.thingspeak.com/update'
TIMEOUT_SEG = 10                 # requests.post(..., timeout=10)
MIN_ENTRE_ENVIOS_SEG = 15        # ThingSpeak gratis: 1 escritura cada 15 s por canal. Lo controla el puente.
DISPOSITIVO_CANAL = 'bloodtek-uno'                   # el canal 1 solo recibe lecturas del Uno físico
VID_ARDUINO = {0x2341, 0x2A03, 0x1A86, 0x0403, 0x10C4}  # Arduino oficial, CH340, FTDI, CP210x
LARGO_LECTURA = 1024             # máximo de bytes por readline(): basura sin salto de línea no llena la memoria
PATRON_CLAVE = re.compile(r'^[A-Z0-9]{16}$')         # así son las Write API Keys de ThingSpeak

# Opciones del .env (todas opcionales). THINGSPEAK_KEY va aparte: es la clave y nunca se muestra.
CONFIG_POR_DEFECTO = {
    'BLOODTEK_PUERTO': '',                          # vacío = se detecta el Arduino
    'BLOODTEK_BAUDIOS': '9600',                     # Serial.begin(9600) del firmware
    'BLOODTEK_ESTADO_JSON': 'datos/estado.json',
    'BLOODTEK_HISTORIAL_CSV': 'datos/historial.csv',
    'BLOODTEK_CARPETA_EXPORTAR': 'datos/exportaciones',
    'BLOODTEK_REINTENTO_PUERTO_SEG': '5',
}


def registrar(nivel, texto):
    """Una línea de registro con la hora del PC: «12:00:30 [INFO] ...»."""
    print('{} [{}] {}'.format(time.strftime('%H:%M:%S'), nivel, texto), flush=True)


class RechazoThingSpeak(Exception):
    """ThingSpeak contestó, pero no guardó el dato (código distinto de 200 o cuerpo «0»)."""


# ------------------------------------------------------------------ configuración (.env)
def cargar_configuracion(ruta_env=None):
    """python-dotenv copia el .env a las variables de entorno (sin pisar las que ya existen).
    Devuelve (config, clave, avisos); avisos es una lista de (nivel, texto)."""
    avisos = []
    ruta_env = Path(ruta_env) if ruta_env else RAIZ / '.env'
    if not ruta_env.is_file() and ruta_env.with_name(ruta_env.name + '.txt').is_file():
        # Error típico en Windows: el Bloc de notas guarda «.env.txt» y el Explorador oculta el «.txt»
        ruta_env = ruta_env.with_name(ruta_env.name + '.txt')
        avisos.append(('WARN', 'Encontré «.env.txt»: renómbralo a «.env» (sin .txt). Por ahora lo uso igual.'))
    try:
        from dotenv import load_dotenv
    except ImportError:
        avisos.append(('WARN', 'Falta python-dotenv: no se lee el .env. Instálalo con: python -m pip install -r requirements.txt'))
    else:
        if ruta_env.is_file():
            load_dotenv(ruta_env, encoding='utf-8-sig')   # -sig: acepta el BOM que agrega algún editor de Windows
        else:
            avisos.append(('WARN', 'No existe {}: copia .env.example como .env y escribe THINGSPEAK_KEY.'.format(ruta_env)))

    cfg = {clave: os.environ.get(clave, '').strip() or valor for clave, valor in CONFIG_POR_DEFECTO.items()}

    def numero(clave, minimo, maximo):
        try:
            valor = int(cfg[clave])
            if not minimo <= valor <= maximo:
                raise ValueError
            return valor
        except ValueError:
            avisos.append(('WARN', '{}={!r} no es válido ({}-{}): se usa {}'.format(
                clave, cfg[clave], minimo, maximo, CONFIG_POR_DEFECTO[clave])))
            return int(CONFIG_POR_DEFECTO[clave])

    def ruta(clave):
        r = Path(cfg[clave])
        return r if r.is_absolute() else RAIZ / r

    clave = os.environ.get('THINGSPEAK_KEY', '').strip().strip('"\'')
    if clave and not PATRON_CLAVE.match(clave):
        avisos.append(('WARN', 'THINGSPEAK_KEY no parece una Write API Key (16 letras mayúsculas y números). '
                               'Se intentará igual; revisa que copiaste la Write y no la Read.'))
    config = {'puerto': cfg['BLOODTEK_PUERTO'] or None,
              'baudios': numero('BLOODTEK_BAUDIOS', 300, 2000000),
              'estado_json': ruta('BLOODTEK_ESTADO_JSON'),
              'historial_csv': ruta('BLOODTEK_HISTORIAL_CSV'),
              'carpeta_exportar': ruta('BLOODTEK_CARPETA_EXPORTAR'),
              'reintento_puerto': numero('BLOODTEK_REINTENTO_PUERTO_SEG', 1, 60)}
    return config, clave or None, avisos


# ------------------------------------------------------------------ ThingSpeak
def publicar(campos, clave, sesion):
    """POST a ThingSpeak. Devuelve el número de entrada (entry_id).
    Éxito = código 200 Y cuerpo distinto de «0»: ThingSpeak contesta 200 aunque rechace el dato
    (clave equivocada o menos de 15 s desde el envío anterior), y en ese caso el cuerpo es «0».
    Lanza RechazoThingSpeak si no guardó, o requests.exceptions.RequestException si no hubo conexión."""
    respuesta = sesion.post(URL_THINGSPEAK, data=dict(campos, api_key=clave), timeout=TIMEOUT_SEG)
    cuerpo = (respuesta.text or '').strip()
    if respuesta.status_code != 200:
        raise RechazoThingSpeak('HTTP {} (respuesta: {!r})'.format(respuesta.status_code, cuerpo[:60]))
    if cuerpo == '0' or not cuerpo.isdigit():
        raise RechazoThingSpeak('respondió {!r}: NO guardó el dato (¿Write API Key incorrecta o '
                                'menos de 15 s desde el envío anterior?)'.format(cuerpo[:40]))
    return int(cuerpo)


class Puente:
    """Procesa cada línea que llega del Uno. Separado del puerto serie para poder probarlo sin placa."""

    def __init__(self, clave, estado, historial, sesion=None, errores_red=None,
                 reloj=time.monotonic, reloj_pared=time.time, log=registrar):
        self.clave, self.estado, self.historial, self.sesion = clave, estado, historial, sesion
        if errores_red is None:
            errores_red = (requests.exceptions.RequestException,) if requests else ()
        self.errores_red = errores_red
        self.reloj, self.reloj_pared, self.log = reloj, reloj_pared, log
        self.aviso_data = False
        self.ultimo_envio = None   # reloj() del último intento de envío
        # Si el puente se reinició hace menos de 15 s de un envío, se respeta igual la espera
        anterior = estado.datos.get('ultimo_envio_thingspeak') or {}
        epoch = anterior.get('epoch')
        if isinstance(epoch, (int, float)) and 0 <= reloj_pared() - epoch < MIN_ENTRE_ENVIOS_SEG:
            self.ultimo_envio = reloj() - (reloj_pared() - epoch)

    def procesar_linea(self, texto):
        """Devuelve qué se hizo con la línea: 'vacia', 'aviso', 'descartada', 'local', 'omitida',
        'publicada', 'rechazada' o 'sin_red' (lo usan las pruebas automáticas)."""
        texto = texto.strip()
        if not texto:
            return 'vacia'
        if not texto.startswith('{'):           # solo las líneas de datos empiezan por «{»
            if texto.startswith('DATA,') and not self.aviso_data:
                self.log('WARN', 'El Uno tiene el firmware viejo (línea DATA,...): sube firmware_uno/, que manda JSON. '
                                 'Las líneas DATA no se guardan.')
                self.aviso_data = True
            self.log('UNO', texto[:170])
            return 'aviso'
        recibido = datos.ahora_utc()            # el Uno no tiene reloj: la hora la pone el PC
        try:
            lectura = datos.interpretar_linea(texto)   # json.loads + claves, tipos, rangos y coherencia
        except ValueError as exc:               # json.JSONDecodeError también es un ValueError
            self.log('WARN', 'Línea descartada: {}'.format(exc))
            self.estado.descartada(str(exc), recibido)
            self.estado.guardar()
            return 'descartada'
        self.historial.agregar(lectura, recibido)      # primero se guarda en el PC, siempre
        self.estado.lectura_valida(lectura, recibido)
        self.log('INFO', '#{seq} glucosa={glucosa} ({estado_glucosa}) bacterias={bacterias} ({estado_bacterias}) '
                         'alerta={a} LED={led_activo}{apagado}'.format(
                             a='SI' if lectura['alerta'] else 'NO',
                             apagado='' if lectura['encendido'] else ' (equipo APAGADO)', **lectura))
        resultado = self._enviar(lectura)
        self.estado.guardar()
        return resultado

    def _enviar(self, lectura):
        if not self.clave or self.sesion is None:
            return 'local'
        if lectura['dispositivo'] != DISPOSITIVO_CANAL:
            self.log('INFO', 'Lectura de {}: se guarda en el PC pero no va al canal 1.'.format(lectura['dispositivo']))
            return 'local'
        if not lectura['encendido']:
            self.log('INFO', 'Equipo APAGADO con el botón: se guarda en el PC pero no se publica.')
            return 'local'
        ahora = self.reloj()
        if self.ultimo_envio is not None and ahora - self.ultimo_envio < MIN_ENTRE_ENVIOS_SEG:
            falta = MIN_ENTRE_ENVIOS_SEG - (ahora - self.ultimo_envio)
            self.log('WARN', 'Envío omitido: pasaron menos de {} s desde el anterior (faltan {:.0f} s). '
                             'La lectura queda guardada en el PC.'.format(MIN_ENTRE_ENVIOS_SEG, falta))
            self.estado.contar('envios_omitidos_15s')
            return 'omitida'
        self.ultimo_envio = ahora               # cuenta el intento, salga bien o mal
        campos = datos.campos_thingspeak(lectura)
        envio = {'hora_utc': datos.ahora_utc(), 'epoch': round(self.reloj_pared(), 1), 'seq': lectura['seq'],
                 'campos': campos}
        try:
            entrada = publicar(campos, self.clave, self.sesion)
        except RechazoThingSpeak as exc:
            self.log('WARN', 'ThingSpeak {}'.format(exc))
            self.estado.contar('rechazos_thingspeak')
            envio.update(resultado='rechazado', detalle=str(exc)[:120])
            resultado = 'rechazada'
        except self.errores_red as exc:         # sin internet, DNS, tiempo agotado...: se registra y se sigue
            self.log('ERROR', 'Sin conexión con ThingSpeak ({}). La lectura queda guardada en el PC.'.format(
                type(exc).__name__))
            self.estado.contar('fallos_red_thingspeak')
            envio.update(resultado='sin_conexion', detalle=type(exc).__name__)
            resultado = 'sin_red'
        else:
            self.log('INFO', 'ThingSpeak guardó la entrada #{} (field1={field1} field2={field2} field3={field3} '
                             'field4={field4} field5={field5})'.format(entrada, **campos))
            self.estado.contar('publicadas_thingspeak')
            envio.update(resultado='ok', entry_id=entrada)
            resultado = 'publicada'
        self.estado.datos['ultimo_envio_thingspeak'] = envio
        return resultado


# ------------------------------------------------------------------ puerto serie
def listar_puertos():
    from serial.tools import list_ports  # viene con pyserial
    # se omiten los puertos internos sin dispositivo (los ttyS* «n/a» de Linux)
    puertos = sorted((x for x in list_ports.comports()
                      if x.vid is not None or (x.description and x.description != 'n/a')), key=lambda x: x.device)
    if not puertos:
        registrar('WARN', 'No hay ningún dispositivo USB serie conectado. ¿Está enchufado? Prueba otro cable '
                          'o puerto USB: algunos cables solo cargan y no transmiten datos.')
        return
    for p in puertos:
        print('  {:16s} {}'.format(p.device, p.description or ''))


def elegir_puerto(puertos):
    """El único puerto que parece un Arduino; None si no hay ninguno o hay varios."""
    candidatos = [x for x in puertos
                  if getattr(x, 'vid', None) in VID_ARDUINO
                  or 'arduino' in (getattr(x, 'description', '') or '').lower()
                  or 'ttyACM' in (getattr(x, 'device', '') or '')]
    return candidatos[0].device if len(candidatos) == 1 else None


def escuchar_puerto(serial, puerto_fijo, baudios, espera, puente):
    """Bucle sin fin: abre el puerto, lee líneas y, si el puerto no existe o se desconecta
    (serial.SerialException), espera unos segundos y lo vuelve a intentar. Solo termina con Ctrl+C."""
    from serial.tools import list_ports
    ultimo_aviso = None
    while True:
        puerto = puerto_fijo or elegir_puerto(list_ports.comports())
        if not puerto:
            aviso = 'No encuentro un único Arduino conectado (¿cable enchufado? ¿hay dos placas?). Reintento cada {} s; ' \
                    'o indica el puerto con --puerto.'.format(espera)
            if aviso != ultimo_aviso:
                registrar('WARN', aviso)
                ultimo_aviso = aviso
            time.sleep(espera)
            continue
        try:
            with serial.Serial(puerto, baudios, timeout=2) as uno:
                registrar('INFO', 'Puerto {} abierto a {} baudios. La primera línea JSON llega unos 30 s después '
                                  '(el Uno se reinicia al abrir el puerto).'.format(puerto, baudios))
                ultimo_aviso = None
                while True:
                    crudo = uno.readline(LARGO_LECTURA)
                    if not crudo:                       # 2 s sin datos: buen momento para guardar filas pendientes
                        puente.historial.vaciar()
                        continue
                    puente.procesar_linea(crudo.decode('utf-8', errors='replace'))
        except (serial.SerialException, OSError) as exc:  # cable desconectado, puerto ocupado o inexistente
            aviso = 'Puerto {} no disponible ({}). Reintento cada {} s...'.format(puerto, str(exc)[:100], espera)
            if aviso != ultimo_aviso:
                registrar('WARN', aviso)
                ultimo_aviso = aviso
            time.sleep(espera)


def exportar(cfg, destino=''):
    """Copia datos/historial.csv a un CSV nuevo con fecha (o al archivo indicado). Devuelve el código de salida."""
    destino = Path(destino) if destino else cfg['carpeta_exportar'] / 'bloodtek_historial_{}.csv'.format(
        time.strftime('%Y%m%d_%H%M%S'))
    try:
        copiadas, malas = datos.exportar_csv(cfg['historial_csv'], destino)
    except FileNotFoundError:
        registrar('WARN', 'Todavía no hay historial ({}): arranca el puente y espera la primera lectura.'.format(
            cfg['historial_csv']))
        return 1
    except (OSError, ValueError) as exc:
        registrar('ERROR', 'No se pudo exportar: {}'.format(exc))
        return 1
    registrar('INFO', '{} lecturas -> {}'.format(copiadas, destino))
    if malas:
        registrar('WARN', '{} filas dañadas del historial no se copiaron.'.format(malas))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description='BloodTek: Uno por USB -> datos/ en el PC -> ThingSpeak canal 1')
    p.add_argument('--puerto', help='COM3... en Windows, /dev/ttyACM0... en Linux; si se omite, se usa el .env o se detecta')
    p.add_argument('--baudios', type=int, default=None, help='por defecto 9600 (o BLOODTEK_BAUDIOS del .env)')
    p.add_argument('--listar', action='store_true', help='muestra los puertos serie disponibles y sale')
    p.add_argument('--sin-thingspeak', action='store_true', help='solo guarda en el PC aunque haya clave en .env')
    p.add_argument('--stdin', action='store_true',
                   help='lee las líneas de la entrada estándar en vez del puerto (pruebas sin Arduino)')
    p.add_argument('--exportar', nargs='?', const='', default=None, metavar='ARCHIVO.csv',
                   help='copia el historial a un CSV nuevo (por defecto en datos/exportaciones/) y sale')
    args = p.parse_args(argv)

    cfg, clave, avisos = cargar_configuracion()
    for nivel, texto in avisos:
        registrar(nivel, texto)
    if args.exportar is not None:               # no hace falta ni pyserial ni el Arduino
        return exportar(cfg, args.exportar)
    serial = None
    if not args.stdin:
        try:
            import serial
        except ImportError:
            registrar('ERROR', 'Falta pyserial. Instálalo con: python -m pip install -r requirements.txt')
            return 1
        if args.listar:
            listar_puertos()
            return 0

    sesion = None
    if args.sin_thingspeak:
        registrar('INFO', 'Modo --sin-thingspeak: las lecturas solo se guardan en el PC.')
        clave = None
    elif not clave:
        registrar('WARN', 'No hay THINGSPEAK_KEY en el .env: las lecturas se guardan SOLO en el PC (no se publican).')
    elif requests is None:
        registrar('WARN', 'Falta requests: no se puede publicar. Instálalo con: python -m pip install -r requirements.txt')
        clave = None
    else:
        sesion = requests.Session()
        registrar('INFO', 'ThingSpeak activado: clave leída del .env; un envío como máximo cada {} s.'.format(
            MIN_ENTRE_ENVIOS_SEG))

    avisar = lambda texto: registrar('WARN', texto)   # noqa: E731  (avisos de los archivos locales)
    estado = datos.EstadoLocal(cfg['estado_json'], 'puente_usb', avisar)   # si estaba dañado, empieza de cero
    historial = datos.Historial(cfg['historial_csv'], avisar)
    estado.datos['thingspeak'] = 'activado' if sesion else 'desactivado'   # nunca la clave, solo si se usa
    estado.guardar()                            # así se sabe enseguida si la carpeta datos/ se puede escribir
    puente = Puente(clave, estado, historial, sesion)
    registrar('INFO', 'Guardando en {} y {}'.format(cfg['historial_csv'], cfg['estado_json']))
    try:
        if args.stdin:
            registrar('INFO', 'Leyendo líneas de la entrada estándar (Ctrl+D en Linux / Ctrl+Z y Enter en Windows para terminar).')
            for linea in sys.stdin:
                puente.procesar_linea(linea)
        else:
            puerto = args.puerto or cfg['puerto']
            registrar('INFO', 'Buscando el Uno en {} (cierra antes el Monitor Serie).'.format(puerto or 'el puerto USB'))
            escuchar_puerto(serial, puerto, args.baudios or cfg['baudios'], cfg['reintento_puerto'], puente)
    except KeyboardInterrupt:
        print()
    historial.vaciar()                          # último intento con las filas que esperaban (archivo bloqueado)
    estado.guardar()
    c = estado.datos['contadores']
    registrar('INFO', 'Detenido. Lecturas guardadas: {}, publicadas en ThingSpeak: {}, descartadas: {}.'.format(
        c.get('lecturas_validas', 0), c.get('publicadas_thingspeak', 0), c.get('lineas_descartadas', 0)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
