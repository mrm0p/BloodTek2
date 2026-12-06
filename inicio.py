"""Ejecutar con python inicio.py. Sin WampServer, PHP ni Flask."""
import csv
import errno  # NUEVO: reconocer "puerto ocupado"
import io
import json
import platform  # NUEVO: version de Python en /api/salud
import sys  # NUEVO
import time  # NUEVO
from datetime import datetime  # NUEVO: nombre del archivo CSV
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from servidor import almacen
from servidor import analisis  # NUEVO
from servidor.nube import LectorThingSpeak

ROOT=Path(__file__).resolve().parent
ESTATICOS = {'index.html': 'text/html; charset=utf-8',  # NUEVO: lista blanca de archivos web con su MIME
             'style.css': 'text/css; charset=utf-8',  # NUEVO
             'app.js': 'text/javascript; charset=utf-8',  # NUEVO
             'img/conejito.png': 'image/png',  # NUEVO: adornos del tema rosado (web/img)
             'img/fresita.png': 'image/png',  # NUEVO
             'img/lazo-2.png': 'image/png',  # NUEVO
             'img/fondo-acuarela.webp': 'image/webp'}  # NUEVO: fondo acuarela del tema rosado
SERVIDOR_POR_DEFECTO = {'host': '127.0.0.1', 'puerto': 8000,  # NUEVO: valores si faltan en config
                        'intervalo_lectura_seg': 20, 'caducidad_seg': 135}  # NUEVO: 135 s (M2, antes 105)
FUENTES_ANALISIS = ('todas', 'arduino', 'wokwi')  # NUEVO
VISTAS_ANALISIS = {  # NUEVO: ruta de la API -> funcion de servidor/analisis.py
    '/api/analisis': analisis.estadisticas,  # NUEVO
    '/api/histograma': analisis.histogramas,  # NUEVO
    '/api/dispersion': analisis.dispersion,  # NUEVO
    '/api/comparativa': analisis.comparativa,  # NUEVO
}  # NUEVO


def cargar_configuracion(ruta=None):  # NUEVO: parametro ruta (para las pruebas)
    if ruta is None:  # NUEVO
        ruta = ROOT/'config.local.json'
        if not ruta.exists():
            ruta=ROOT/'config.example.json'
    ruta = Path(ruta)  # NUEVO
    try:  # NUEVO
        c=json.loads(ruta.read_text(encoding='utf-8-sig'))  # NUEVO: utf-8-sig acepta el BOM del Bloc de notas
    except json.JSONDecodeError as error:  # NUEVO
        sys.exit('[ERROR] {} no es JSON valido (linea {}, columna {}): {}'.format(  # NUEVO
            ruta.name, error.lineno, error.colno, error.msg))  # NUEVO
    except OSError as error:  # NUEVO
        sys.exit('[ERROR] No se pudo leer {}: {}'.format(ruta, error))  # NUEVO
    if not isinstance(c, dict):  # NUEVO
        sys.exit('[ERROR] {} debe contener un objeto JSON {{...}}'.format(ruta.name))  # NUEVO
    c.setdefault('servidor', {})  # NUEVO: claves de config.example.json con sus valores por defecto
    for clave, valor in SERVIDOR_POR_DEFECTO.items():  # NUEVO
        c['servidor'].setdefault(clave, valor)  # NUEVO
    c.setdefault('thingspeak', {})  # NUEVO
    for source in ('arduino','wokwi'):
        c['thingspeak'].setdefault(source,{'channel_id':0,'read_api_key':''})
    return c


def _entero(params, nombre, defecto, minimo, maximo):  # NUEVO: lee un entero de la URL acotado
    try:  # NUEVO
        valor = int(params.get(nombre, [defecto])[0])  # NUEVO
    except (TypeError, ValueError):  # NUEVO
        valor = defecto  # NUEVO
    return max(minimo, min(maximo, valor))  # NUEVO


def crear_manejador(lector, cache):  # NUEVO: antes la clase vivia dentro de servidor(); asi se puede probar
    class Handler(BaseHTTPRequestHandler):
        def respond(self,code,content,mime,extra=None,cache_control='no-store'):  # NUEVO: extra y cache_control
            self.send_response(code)
            if mime:  # NUEVO: las respuestas 304 no llevan tipo
                self.send_header('Content-Type',mime)
            self.send_header('Content-Length',str(len(content)))
            self.send_header('Cache-Control',cache_control)  # NUEVO: parametro
            self.send_header('X-Content-Type-Options','nosniff')
            for nombre, valor in (extra or {}).items():  # NUEVO: ETag, Content-Disposition...
                self.send_header(nombre, valor)  # NUEVO
            self.end_headers()
            try:  # NUEVO
                self.wfile.write(content)
            except (BrokenPipeError, ConnectionResetError):  # NUEVO: la web cancelo (cambio de pestana)
                pass  # NUEVO
        def json_response(self,d,code=200):
            self.respond(code,json.dumps(d,ensure_ascii=False).encode('utf-8'),'application/json; charset=utf-8')
        def analisis_response(self, ruta, params):  # NUEVO: vistas de analisis con cache + ETag
            fuente = params.get('fuente', ['todas'])[0]  # NUEVO
            if fuente not in FUENTES_ANALISIS:  # NUEVO
                self.json_response({'error': 'fuente debe ser todas, arduino o wokwi'}, 400)  # NUEVO
                return  # NUEVO
            if ruta == '/api/comparativa':  # NUEVO: la comparativa siempre usa las dos fuentes
                fuente = 'todas'  # NUEVO
            limite = _entero(params, 'limite', 1000, 10, 5000)  # NUEVO
            def generar():  # NUEVO: solo se ejecuta si ThingSpeak trajo lecturas nuevas
                filas = almacen.lecturas_analisis(fuente, limite)  # NUEVO
                return {'fuente': fuente, 'limite': limite, **VISTAS_ANALISIS[ruta](filas)}  # NUEVO
            cuerpo, etag = cache.obtener((ruta, fuente, limite), almacen.version(), generar)  # NUEVO
            if self.headers.get('If-None-Match') == etag:  # NUEVO: el navegador ya tiene esta version
                self.respond(304, b'', None, {'ETag': etag}, 'no-cache')  # NUEVO: 304 sin cuerpo
                return  # NUEVO
            self.respond(200, cuerpo, 'application/json; charset=utf-8', {'ETag': etag}, 'no-cache')  # NUEVO
        def do_GET(self):
            url=urlparse(self.path)
            params=parse_qs(url.query)
            if url.path=='/api/estado':
                # NUEVO: el hilo de sondeo mantiene los datos al dia; aqui solo se lee la memoria
                mode=params.get('modo',['auto'])[0]
                ligero=params.get('ligero',['0'])[0]=='1'  # NUEVO: sin historial
                self.json_response(lector.obtener(mode, ligero))  # NUEVO: ligero
                return
            if url.path=='/api/historial':
                source=params.get('fuente',[''])[0]
                self.json_response({'lecturas':almacen.historico(source,200)})
                return
            if url.path=='/api/eventos':
                self.json_response({'eventos':almacen.eventos()})
                return
            if url.path=='/api/exportar.csv':
                source=params.get('fuente',[''])[0]
                rows=list(reversed(almacen.historico(source,1000)))
                out=io.StringIO(); cols=['fuente_id','fecha_utc','glucosa','bacterias','estado_glucosa_codigo','estado_bacterias_codigo','alerta','estado_codigo','entry_id']  # 5-dic: campos nuevos
                writer=csv.DictWriter(out,fieldnames=cols,extrasaction='ignore');writer.writeheader();writer.writerows(rows)
                nombre='bloodtek_{}_{}.csv'.format(source if source in ('arduino','wokwi') else 'todas',  # NUEVO
                                                   datetime.now().strftime('%Y%m%d_%H%M'))  # NUEVO
                self.respond(200,out.getvalue().encode('utf-8-sig'),'text/csv; charset=utf-8',
                             {'Content-Disposition':'attachment; filename="{}"'.format(nombre)})  # NUEVO
                return
            if url.path=='/api/salud':  # NUEVO: diagnostico rapido del servidor
                self.json_response({'ok': True,  # NUEVO
                                    'version': almacen.version(),  # NUEVO
                                    'lecturas': almacen.contar_por_fuente(),  # NUEVO
                                    'sondeos': lector.sondeos,  # NUEVO
                                    'ultimo_sondeo_epoch': lector.ultimo_sondeo,  # NUEVO
                                    'intervalo_seg': lector.intervalo,  # NUEVO
                                    'caducidad_seg': lector.caducidad,  # NUEVO
                                    'reloj': lector.estado_reloj(),  # NUEVO (M3): desfase del reloj del PC con ThingSpeak
                                    'cache': cache.estado(),  # NUEVO
                                    'python': platform.python_version(),  # NUEVO
                                    'activo_seg': round(time.monotonic() - lector.arrancar)})  # NUEVO
                return  # NUEVO
            if url.path in VISTAS_ANALISIS:  # NUEVO
                self.analisis_response(url.path, params)  # NUEVO
                return  # NUEVO
            name='index.html' if url.path=='/' else url.path.lstrip('/')
            if name not in ESTATICOS:  # NUEVO: usa la lista blanca
                self.respond(404,b'No encontrado','text/plain; charset=utf-8');return
            self.respond(200,(ROOT/'web'/name).read_bytes(),ESTATICOS[name])  # NUEVO: MIME desde la lista
        def log_request(self,code='-',size='-'):  # NUEVO: no llenar la consola con sondeos correctos
            if self.path.startswith('/api/') and str(getattr(code,'value',code)) in ('200','304'):  # NUEVO
                return  # NUEVO
            super().log_request(code,size)  # NUEVO
        def log_message(self,format,*args):
            print('[WEB]',format%args)  # NUEVO: el filtrado se hace en log_request
    return Handler  # NUEVO


class ServidorHTTP(ThreadingHTTPServer):  # NUEVO
    # NUEVO: en Windows SO_REUSEADDR deja arrancar DOS servidores en el mismo puerto sin error
    allow_reuse_address = sys.platform != 'win32'  # NUEVO


def crear_servidor(config, lector, cache=None):  # NUEVO
    srv=config['servidor']
    host=srv.get('host','127.0.0.1')
    port=int(srv.get('puerto',8000))
    return ServidorHTTP((host,port), crear_manejador(lector, cache or analisis.CacheJSON()))  # NUEVO


def servidor():
    config=cargar_configuracion()
    try:  # 5-dic: una base de la version anterior (otros canales y campos) se archiva y se empieza otra
        base=almacen.iniciar()
    except almacen.MigracionError as error:  # la base quedo como estaba; no se arranca a medias
        sys.exit('[ERROR] ' + str(error))
    if base.get('archivada'):
        print('[BASE] La base local era de la version anterior (otros canales y campos).')
        print('[BASE] Se guardo como {} y se empieza una nueva.'.format(base['archivada']))
    for source in ('arduino','wokwi'):
        almacen.actualizar_canal(source, config['thingspeak'][source].get('channel_id',0))
    lector=LectorThingSpeak(config)
    analisis.TOPE_SEG=lector.caducidad  # NUEVO: los huecos de las graficas usan la misma caducidad
    port=int(config['servidor']['puerto'])
    try:  # NUEVO
        http=crear_servidor(config, lector)  # NUEVO
    except OSError as error:  # NUEVO
        if error.errno in (errno.EADDRINUSE, 10048):  # NUEVO: 10048 = WSAEADDRINUSE (Windows)
            sys.exit('[ERROR] El puerto {} ya esta en uso: ¿hay otro inicio.py abierto? '  # NUEVO
                     'Cierralo o cambia "puerto" en config.local.json.'.format(port))  # NUEVO
        raise  # NUEVO
    lector.iniciar_sondeo()  # NUEVO: la primera consulta corre en segundo plano; la web abre al instante
    print('='*55)
    print(' BLOODTEK — THINGSPEAK · ARDUINO UNO (USB) + RESPALDO WOKWI (ESP32 SIMULADO)')
    print(' DASHBOARD: http://127.0.0.1:{}'.format(port))
    for source in ('arduino','wokwi'):
        print(' CANAL {:8s}: {}'.format(source.upper(),config['thingspeak'][source]['channel_id'] or 'PENDIENTE'))
    print(' SQLite local: database/bloodtek_cache.sqlite3')
    print(' Diagnostico : http://127.0.0.1:{}/api/salud'.format(port))  # NUEVO
    print(' Detener: Ctrl + C')
    print('='*55)
    try: http.serve_forever()
    except KeyboardInterrupt: print('\n[FIN] Servidor detenido')
    finally:
        lector.detener_sondeo()  # NUEVO
        http.server_close()

if __name__=='__main__': servidor()
