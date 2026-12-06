"""ThingSpeak es la fuente remota principal. Esta clase solo lee, no publica."""
import json
import threading
import time
from datetime import datetime, timedelta, timezone  # NUEVO: reloj del PC frente al de ThingSpeak (M3)
from email.utils import parsedate_to_datetime  # NUEVO: cabecera HTTP Date
from http.client import HTTPException  # NUEVO: IncompleteRead/BadStatusLine no heredan de OSError
from urllib.parse import urlencode
from urllib.request import urlopen
from urllib.error import HTTPError, URLError
from .logica import validar_lectura, elegir_fuente, estado_fuente  # NUEVO: estado_fuente
from . import almacen

URL = 'https://api.thingspeak.com/channels/{}/feeds.json?{}'
# NUEVO: LIMITES DE THINGSPEAK (version gratuita) que afectan a la LECTURA:
# NUEVO: - leer no tiene limite de frecuencia, pero cada consulta devuelve como MAXIMO 8000 resultados;
# NUEVO: - un canal solo cambia cada >= 15 s (limite de escritura), asi que sondear mas seguido que cada
# NUEVO:   15-20 s no trae datos nuevos: el sondeo es de 20 s (configurable, nunca menos de 15 s);
# NUEVO: - las fechas (created_at) llegan en UTC y los valores de los campos como TEXTO (pueden venir vacios o null).
MAX_RESULTADOS = 8000       # NUEVO: tope de ThingSpeak por consulta; ninguna peticion pide mas
SONDEO_MIN_SEG = 15         # NUEVO
DESFASE_MAX_SEG = 10        # NUEVO (M3): diferencia tolerada entre el reloj del PC y el de ThingSpeak
RESULTADOS_NORMAL = 50      # NUEVO: consulta periodica (cubre ~25 min de hueco a 1 lectura cada 30 s)
RESULTADOS_INICIAL = 1000   # NUEVO: al arrancar o tras un error se recupera el historico reciente
MAX_BYTES = 2000000         # NUEVO: 1000 entradas ocupan ~200 KB; antes el limite era 120 KB
ERRORES_CONSULTA = (OSError, HTTPError, URLError, ValueError, RuntimeError,  # NUEVO: tupla con nombre
                    HTTPException, AttributeError, TypeError, KeyError)  # NUEVO: respuestas truncadas o raras

class LectorThingSpeak:
    def __init__(self, config):
        self.config = config
        self.lock = threading.RLock()
        # NUEVO: configurado=None significa "todavia no consultado" (la web muestra CONSULTANDO)
        self.estado = {'arduino': {'ultima': None,'historial':[],'error':None,'configurado':None},  # NUEVO: None
                       'wokwi': {'ultima': None,'historial':[],'error':None,'configurado':None}}  # NUEVO: None
        self.ultima_peticion = {'arduino':0.0,'wokwi':0.0}
        self.actualizando = set()
        self.intervalo = max(SONDEO_MIN_SEG, int(config['servidor'].get('intervalo_lectura_seg',20)))  # NUEVO: constante
        self.caducidad = max(45,int(config['servidor'].get('caducidad_seg',135)))  # NUEVO: 135 s por defecto (M2)
        self.arrancar = time.monotonic()
        self.sincronizado = {'arduino': False, 'wokwi': False}  # NUEVO: False => pedir RESULTADOS_INICIAL
        self.sondeos = 0  # NUEVO: rondas de consulta completadas
        self.ultimo_sondeo = None  # NUEVO: epoch de la ultima ronda
        self._parar = threading.Event()  # NUEVO
        self._hilo = None  # NUEVO
        self.reloj = None  # NUEVO (M3): {'desfase_seg', 'fuera_de_hora', ...} tras la primera respuesta
        self.aviso_formato = set()  # NUEVO: canales que ya avisaron de entradas con formato anterior

    def _leer(self, fuente):
        conf = self.config['thingspeak'][fuente]
        channel_id = int(conf.get('channel_id',0))
        if not channel_id:
            return {'ultima':None,'historial':[],'error':'Canal no configurado','configurado':False}
        query = {'results': min(MAX_RESULTADOS, RESULTADOS_NORMAL if self.sincronizado[fuente] else RESULTADOS_INICIAL)}  # NUEVO: tope 8000
        if conf.get('read_api_key'):
            query['api_key'] = conf['read_api_key']
        url = URL.format(channel_id,urlencode(query))
        with urlopen(url,timeout=15) as r:  # NUEVO: 15 s (corre en segundo plano, ya no bloquea la web)
            if r.status != 200: raise RuntimeError('HTTP ' + str(r.status))
            cabeceras = getattr(r, 'headers', None)  # NUEVO (M3): sin cabeceras no se compara (nunca falla la lectura)
            self._comparar_reloj(cabeceras.get('Date') if cabeceras is not None else None)  # NUEVO (M3)
            payload = json.loads(r.read(MAX_BYTES).decode('utf-8'))  # NUEVO: MAX_BYTES
        if not isinstance(payload, dict):  # NUEVO: ThingSpeak responde -1 si el canal/clave no son validos
            raise ValueError('Respuesta inesperada de ThingSpeak: revisa Channel ID y Read API Key')  # NUEVO
        feeds = payload.get('feeds')
        if not isinstance(feeds,list): raise ValueError('Sin lista feeds')
        validos=[]
        ignoradas=0  # NUEVO
        for f in feeds:
            try:
                validos.append(validar_lectura(f,fuente))
            except ValueError:
                ignoradas+=1  # NUEVO: entradas viejas (con infeccion) o incoherentes
        if ignoradas and fuente not in self.aviso_formato:  # NUEVO: un solo aviso por canal y arranque
            self.aviso_formato.add(fuente)  # NUEVO
            almacen.agregar_evento(fuente,'AVISO','Entradas con formato anterior ignoradas ({})'.format(ignoradas))  # NUEVO
        validos.sort(key=lambda d:(d['fecha_utc'],d['entry_id']))  # NUEVO: la ultima es la mas nueva POR FECHA
        if validos: almacen.agregar_lecturas(fuente,validos)
        return {'ultima':validos[-1] if validos else None,'historial':validos[-45:],
                'error':None,'configurado':True}

    def _comparar_reloj(self, fecha_http):  # NUEVO (M3)
        # NUEVO: compara la cabecera Date de ThingSpeak con la hora del PC. Si el PC va mas de 10 s
        # NUEVO: adelantado o atrasado, las edades se calculan con la hora de ThingSpeak y la web avisa.
        if not fecha_http:  # NUEVO
            return  # NUEVO
        try:  # NUEVO
            remoto = parsedate_to_datetime(fecha_http)  # NUEVO
        except (TypeError, ValueError, IndexError):  # NUEVO: cabecera rara: no se usa
            return  # NUEVO
        if remoto.tzinfo is None:  # NUEVO
            remoto = remoto.replace(tzinfo=timezone.utc)  # NUEVO
        desfase = round((self._utc_now() - remoto).total_seconds(), 1)  # NUEVO: + = el PC va adelantado
        with self.lock:  # NUEVO
            self.reloj = {'desfase_seg': desfase, 'fuera_de_hora': abs(desfase) > DESFASE_MAX_SEG,  # NUEVO
                          'limite_seg': DESFASE_MAX_SEG, 'comprobado_epoch': time.time()}  # NUEVO

    def estado_reloj(self):  # NUEVO: para /api/salud y /api/estado
        with self.lock:  # NUEVO
            return dict(self.reloj) if self.reloj else {'desfase_seg': None, 'fuera_de_hora': False,  # NUEVO
                                                        'limite_seg': DESFASE_MAX_SEG, 'comprobado_epoch': None}  # NUEVO

    def actualizar(self, forzar=False):
        ahora = time.monotonic()
        leidas = 0  # NUEVO
        for fuente in ('arduino','wokwi'):
            with self.lock:
                if fuente in self.actualizando or (not forzar and ahora-self.ultima_peticion[fuente]<self.intervalo):
                    continue
                self.ultima_peticion[fuente]=ahora
                self.actualizando.add(fuente)
            leidas += 1  # NUEVO
            estado = None  # NUEVO: evita un NameError en finally si algo falla de forma inesperada
            try:
                estado = self._leer(fuente)
            except ERRORES_CONSULTA as error:  # NUEVO: tupla ampliada
                self.sincronizado[fuente] = False  # NUEVO: al recuperarse se vuelve a pedir el historico
                with self.lock:
                    prev=self.estado[fuente]
                # NUEVO: configurado=True -> la web muestra ERROR DE RED y no NO CONFIGURADO
                estado={**prev,'error': f'{type(error).__name__}: {str(error)[:160]}','configurado':True}  # NUEVO
                # Mantener las ultimas lecturas COMO CACHE, nunca indicar que se recibieron nuevas.
                if not prev.get('error'):
                    if isinstance(error,HTTPError) and error.code in (400,401,404):  # NUEVO: canal o Read Key mal
                        almacen.agregar_evento(fuente,'ERROR','ThingSpeak HTTP {} en el canal {}'.format(  # NUEVO
                            error.code,self.config['thingspeak'][fuente].get('channel_id')))  # NUEVO
                    else:  # NUEVO
                        almacen.agregar_evento(fuente,'AVISO','Error al consultar ThingSpeak: '+str(error)[:100])  # NUEVO
            else:
                self.sincronizado[fuente] = bool(estado.get('configurado'))  # NUEVO
                with self.lock:
                    prev_err=self.estado[fuente].get('error')
                if prev_err and estado.get('configurado'):
                    almacen.agregar_evento(fuente,'INFO','Consulta ThingSpeak recuperada')
            finally:
                with self.lock:
                    if estado is not None:  # NUEVO
                        self.estado[fuente]=estado
                    self.actualizando.discard(fuente)
        if leidas:  # NUEVO
            with self.lock:  # NUEVO
                self.sondeos += 1  # NUEVO
                self.ultimo_sondeo = time.time()  # NUEVO

    # NUEVO: ---------- sondeo en segundo plano ----------
    def iniciar_sondeo(self):  # NUEVO
        # NUEVO: consulta ThingSpeak cada `intervalo` segundos en un hilo propio;
        # NUEVO: /api/estado responde al instante desde memoria aunque ThingSpeak vaya lento.
        if self._hilo is not None and self._hilo.is_alive():  # NUEVO
            return self._hilo  # NUEVO
        self._parar.clear()  # NUEVO
        self._hilo = threading.Thread(target=self._bucle_sondeo, name='sondeo-thingspeak', daemon=True)  # NUEVO
        self._hilo.start()  # NUEVO
        return self._hilo  # NUEVO

    def _bucle_sondeo(self):  # NUEVO
        while not self._parar.is_set():  # NUEVO
            try:  # NUEVO
                self.actualizar(forzar=True)  # NUEVO
            except Exception as error:  # NUEVO: el hilo nunca debe morir; se registra y se sigue
                print('[SONDEO] Error inesperado:', type(error).__name__, str(error)[:160])  # NUEVO
            self._parar.wait(self.intervalo)  # NUEVO: espera interrumpible por detener_sondeo()

    def detener_sondeo(self, espera=5):  # NUEVO
        self._parar.set()  # NUEVO
        if self._hilo is not None:  # NUEVO
            self._hilo.join(espera)  # NUEVO

    def obtener(self, modo='auto', ligero=False):  # NUEVO: parametro ligero
        if modo not in ('auto','arduino','wokwi'): modo='auto'
        with self.lock:
            # NUEVO: ligero=True omite 'historial' (el Resumen no lo usa): menos JSON en cada sondeo
            estados={f: {k: v for k, v in d.items() if not (ligero and k == 'historial')}  # NUEVO
                     for f, d in self.estado.items()}  # NUEVO
            estados=json.loads(json.dumps(estados))  # copia profunda, como antes
            ultimo_sondeo=self.ultimo_sondeo  # NUEVO
        ahora=self._utc_now()  # NUEVO: una sola marca de tiempo para todo el calculo
        reloj=self.estado_reloj()  # NUEVO (M3)
        if reloj['fuera_de_hora']:  # NUEVO: el reloj del PC no es fiable: se usa la hora de ThingSpeak
            ahora=ahora-timedelta(seconds=reloj['desfase_seg'])  # NUEVO
        for d in estados.values():  # NUEVO: estado y edad de cada fuente calculados en el servidor
            d.update(estado_fuente(d, ahora, self.caducidad))  # NUEVO
        # Si no se puede consultar ThingSpeak no se afirma que el equipo este EN_LINEA.
        seleccion=elegir_fuente(estados,ahora,self.caducidad,modo)
        if seleccion['fuente'] in estados and estados[seleccion['fuente']].get('error') and estados[seleccion['fuente']].get('configurado'):
            seleccion={**seleccion,'estado_conexion':'NO_VERIFICABLE'}
        return {'fuentes':estados,'seleccion':seleccion,'modo':modo,
                'caducidad_seg':self.caducidad,'fuente_principal':'arduino',
                'actualizado_epoch':time.time(),
                'ultimo_sondeo_epoch':ultimo_sondeo,  # NUEVO
                'version':almacen.version(),  # NUEVO: la web la compara para refrescar graficos
                'reloj':reloj,  # NUEVO (M3): desfase del reloj del PC con ThingSpeak
                'ahora_utc_epoch':ahora.timestamp()}  # NUEVO: hora que uso el servidor (corregida si hace falta)

    @staticmethod
    def _utc_now():
        return datetime.now(timezone.utc)  # NUEVO: imports arriba
