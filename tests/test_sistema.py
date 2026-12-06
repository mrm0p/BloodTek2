"""Pruebas automáticas de BloodTek (solo biblioteca estándar; las que necesitan g++, requests o
python-dotenv se saltan solas si no están instalados).

REESCRITO (5-dic-2026, cierre del proyecto) para el formato nuevo: JSON por serie, field1-field5,
puente en puente/, firmware en firmware_uno/ y wokwi_esp32/. Nunca tocan la caché SQLite real ni
los archivos de datos/: todo se hace en carpetas temporales.

    python -m unittest discover -s tests -v        (o ./iniciar.sh --comprobar / COMPROBAR.bat)
"""
import contextlib
import csv
import importlib.util
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'puente'))

import bloodtek_datos as datos  # noqa: E402
import puente_usb_thingspeak as puente_usb  # noqa: E402
import inicio  # noqa: E402
from servidor import almacen, analisis, nube  # noqa: E402
from servidor.logica import elegir_fuente, estado_fuente, validar_lectura  # noqa: E402
from servidor.nube import LectorThingSpeak  # noqa: E402


def claves_privadas():
    """Write API Keys reales, leídas de los archivos privados (.env y wokwi_esp32/secrets.h, ambos en
    .gitignore). No se escriben aquí: este archivo sí se versiona."""
    claves = set()
    for ruta, patron in ((ROOT / '.env', r'(?m)^\s*THINGSPEAK_KEY\s*=\s*([A-Z0-9]{16})\s*$'),
                         (ROOT / 'wokwi_esp32' / 'secrets.h', r'THINGSPEAK_WRITE_KEY\s+"([A-Z0-9]{16})"')):
        if ruta.exists():
            claves.update(re.findall(patron, ruta.read_text(encoding='utf-8-sig', errors='ignore')))
    return claves


CABECERA = ROOT / 'firmware_uno' / 'include' / 'bloodtek_comun.h'
MAIN_UNO = ROOT / 'firmware_uno' / 'src' / 'main.cpp'
SKETCH_ESP32 = ROOT / 'wokwi_esp32' / 'sketch.ino'
DIAGRAMA = ROOT / 'wokwi_esp32' / 'diagram.json'


def entrada(id_=1, fuente='wokwi', fecha=None, **campos):
    """Entrada de ThingSpeak como la devuelve feeds.json (valores como texto). Por defecto: normal."""
    d = {'entry_id': id_, 'created_at': fecha or datetime.now(timezone.utc).isoformat(),
         'field1': '120', 'field2': '20', 'field3': '1', 'field4': '1', 'field5': '0'}
    d.update(campos)
    return d


def lectura(fuente='wokwi', segundos=0, glucosa=120, bacterias=20, estado=0, alerta=0):
    """Fila con la forma de almacen.lecturas_analisis(); segundos = desplazamiento desde una hora fija."""
    t = datetime(2026, 12, 1, 22, 0, 0, tzinfo=timezone.utc) + timedelta(seconds=segundos)
    return {'fuente_id': fuente, 'fecha_utc': t.isoformat().replace('+00:00', 'Z'), 'glucosa': glucosa,
            'bacterias': bacterias, 'estado_codigo': estado, 'alerta': alerta}


def linea_valida(**cambios):
    obj = datos.construir_lectura('bloodtek-uno', 12, 360, 213, 16, True)
    obj.update(cambios)
    return datos.a_linea_json(obj)


def sin_comentarios_c(texto):
    """Quita // y /* */ sin tocar las cadenas ("http://...")."""
    salida, i, n = [], 0, len(texto)
    while i < n:
        if texto[i] == '"':
            j = i + 1
            while j < n and texto[j] != '"':
                j += 2 if texto[j] == '\\' else 1
            salida.append(texto[i:j + 1])
            i = j + 1
        elif texto.startswith('//', i):
            i = texto.find('\n', i) if '\n' in texto[i:] else n
        elif texto.startswith('/*', i):
            i = texto.find('*/', i) + 2
        else:
            salida.append(texto[i])
            i += 1
    return ''.join(salida)


def cargar_modulo(nombre, ruta):
    spec = importlib.util.spec_from_file_location(nombre, ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


# =============================================================================== panel: validación
class TestValidacionPanel(unittest.TestCase):
    def test_valida_los_cinco_campos(self):
        d = validar_lectura(entrada(fuente='arduino', field1='213', field2='16', field3='2', field4='1', field5='1'), 'arduino')
        self.assertEqual((d['glucosa'], d['bacterias'], d['estado_glucosa'], d['estado_bacterias'], d['alerta']),
                         (213, 16, 'alto', 'normal', 1))
        self.assertEqual((d['estado'], d['estado_codigo'], d['led'], d['fuente']), ('CRITICO', 2, 'ROJO', 'arduino'))
        d = validar_lectura(entrada(), 'wokwi')
        self.assertEqual((d['estado'], d['led'], d['alerta']), ('NORMAL', 'VERDE', 0))

    def test_codigos_incoherentes_se_rechazan(self):
        for cambios in ({'field3': '0'}, {'field3': '2'}, {'field4': '2'}, {'field5': '1'},
                        {'field1': '60', 'field3': '0', 'field5': '0'}):
            with self.assertRaises(ValueError, msg=cambios):
                validar_lectura(entrada(**cambios), 'wokwi')
        d = validar_lectura(entrada(field1='60', field3='0', field5='1'), 'wokwi')    # bajo y con alerta: vale
        self.assertEqual((d['estado_glucosa'], d['estado']), ('bajo', 'ALERTA'))

    def test_texto_vacio_o_null_no_rompe(self):   # ThingSpeak manda TEXTO; nunca TypeError/KeyError
        for campo in ('field1', 'field2', 'field3', 'field4', 'field5'):
            for raro in (None, '', '  ', 'abc', '12.5', '1e2', 'NaN', True, [], {}):
                d = entrada()
                d[campo] = raro
                with self.assertRaises(ValueError, msg=(campo, raro)):
                    validar_lectura(d, 'wokwi')
            d = entrada()
            del d[campo]
            with self.assertRaises(ValueError):
                validar_lectura(d, 'arduino')
        for raro in (None, '', 'ayer', '2026-12-05T12:00:00'):    # sin zona horaria tampoco vale
            with self.assertRaises(ValueError):
                validar_lectura(entrada(created_at=raro), 'wokwi')
        for raro in (None, '5', 0, -3):
            with self.assertRaises(ValueError):
                validar_lectura(entrada(entry_id=raro), 'wokwi')
        for raro in (None, 'texto', [1, 2], 7):
            with self.assertRaises(ValueError):
                validar_lectura(raro, 'wokwi')
        self.assertEqual(validar_lectura(entrada(field1=' 120 '), 'wokwi')['glucosa'], 120)

    def test_fecha_utc_y_fuera_de_rango(self):
        self.assertEqual(validar_lectura(entrada(fecha='2026-12-05T07:00:00-05:00'), 'wokwi')['fecha_utc'],
                         '2026-12-05T12:00:00Z')
        for campo, valor in (('field1', '0'), ('field1', '999'), ('field2', '101'), ('field3', '3'), ('field5', '2')):
            with self.assertRaises(ValueError, msg=(campo, valor)):
                validar_lectura(entrada(**{campo: valor}), 'wokwi')

    def test_fallback_y_preferencia(self):
        now = datetime.now(timezone.utc)
        a = validar_lectura(entrada(1, 'arduino', (now - timedelta(seconds=200)).isoformat()), 'arduino')
        w = validar_lectura(entrada(2, 'wokwi', now.isoformat()), 'wokwi')
        self.assertEqual(elegir_fuente({'arduino': {'ultima': a}, 'wokwi': {'ultima': w}}, now, 135)['fuente'], 'wokwi')
        a = validar_lectura(entrada(1, 'arduino', now.isoformat()), 'arduino')
        self.assertEqual(elegir_fuente({'arduino': {'ultima': a}, 'wokwi': {'ultima': w}}, now, 135)['fuente'], 'arduino')

    def test_error_nube_no_marca_online(self):
        now = datetime.now(timezone.utc)
        a = validar_lectura(entrada(1, 'arduino', now.isoformat()), 'arduino')
        w = validar_lectura(entrada(2, 'wokwi', now.isoformat()), 'wokwi')
        sel = elegir_fuente({'arduino': {'ultima': a, 'configurado': True, 'error': 'HTTP 503'}, 'wokwi': {'ultima': w}}, now, 135)
        self.assertEqual((sel['fuente'], sel['estado_conexion']), ('arduino', 'NO_VERIFICABLE'))
        vieja = validar_lectura(entrada(1, 'arduino', (now - timedelta(seconds=136)).isoformat()), 'arduino')
        sel = elegir_fuente({'arduino': {'ultima': vieja, 'configurado': True, 'error': 'HTTP 503'}, 'wokwi': {'ultima': w}}, now, 135)
        self.assertEqual(sel['fuente'], 'wokwi')

    def test_url_publica_y_privada(self):
        cfg = {'servidor': {'intervalo_lectura_seg': 20, 'caducidad_seg': 135},
               'thingspeak': {'arduino': {'channel_id': 100, 'read_api_key': 'KEY_PRIVATE'},
                              'wokwi': {'channel_id': 101, 'read_api_key': ''}}}
        c, urls = LectorThingSpeak(cfg), []

        class Respuesta:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def read(self, n):
                return json.dumps({'feeds': [entrada()]}).encode()
        with patch('servidor.nube.urlopen', side_effect=lambda url, timeout: urls.append(url) or Respuesta()), \
                patch('servidor.nube.almacen.agregar_lecturas'):
            c._leer('wokwi')
            c._leer('arduino')
        self.assertIn('/channels/101/feeds.json', urls[0])
        self.assertNotIn('KEY_PRIVATE', urls[0])
        self.assertIn('api_key=KEY_PRIVATE', urls[1])


# =============================================================================== panel: análisis
class TestAnalisis(unittest.TestCase):
    def test_histograma_bordes_de_cubeta(self):
        h = analisis.histograma([40, 49, 50, 249, 250, 251], 40, 250, 10)
        self.assertEqual(len(h['frecuencias']), 21)
        self.assertEqual(h['frecuencias'][:2], [2, 1])
        self.assertEqual(h['frecuencias'][-1], 2)
        self.assertEqual((h['total'], h['fuera_de_rango']), (5, 1))

    def test_estadisticas_con_todas_las_lecturas(self):   # un equipo apagado no publica: todas cuentan
        filas = [lectura('arduino', 0, 100), lectura('arduino', 30, 110), lectura('arduino', 60, 120)]
        e = analisis.estadisticas(filas)
        self.assertEqual((e['glucosa']['media'], e['glucosa']['mediana'], e['glucosa']['desviacion']), (110, 110, 10.0))
        self.assertEqual((e['lecturas'], e['lecturas_activas']), (3, 3))
        self.assertEqual(list(e['estados']), ['NORMAL', 'ALERTA', 'CRITICO'])

    def test_tiempo_por_estado_con_tope_de_hueco(self):
        filas = [lectura('arduino', 0, estado=0), lectura('arduino', 30, estado=1), lectura('arduino', 600, estado=2)]
        t = analisis.tiempo_por_estado(filas, tope_seg=135)
        self.assertEqual((t['NORMAL']['segundos'], t['ALERTA']['segundos'], t['CRITICO']['segundos']), (30, 135, 30))
        self.assertEqual(t['ALERTA']['porcentaje'], 69.2)

    def test_regresion_y_dispersion(self):
        r = analisis.regresion_lineal([[100, 20], [120, 40], [140, 60]])
        self.assertEqual((r['pendiente'], r['intercepto'], r['r'], r['fuerza']), (1.0, -80.0, 1.0, 'fuerte'))
        self.assertIsNone(analisis.regresion_lineal([[100, 20], [100, 40]]))
        d = analisis.dispersion([lectura('wokwi', 0, 100, 20), lectura('wokwi', 30, 100, 20), lectura('arduino', 0, 130, 35)])
        self.assertEqual((d['n'], d['puntos']['wokwi'], d['puntos']['arduino']), (3, [[100, 20, 2]], [[130, 35, 1]]))

    def test_series_cortan_huecos(self):
        filas = [lectura('wokwi', 0), lectura('wokwi', 30), lectura('wokwi', 400)]
        s = analisis.series_tiempo(filas, tope_seg=135)['wokwi']
        self.assertEqual([p[1] for p in s], [120, 120, None, 120])

    def test_cache_solo_recalcula_con_version_nueva(self):
        cache, llamadas = analisis.CacheJSON(), []
        generar = lambda: llamadas.append(1) or {'a': 1}   # noqa: E731
        c1, e1 = cache.obtener('k', 1, generar)
        c2, e2 = cache.obtener('k', 1, generar)
        cache.obtener('k', 2, generar)
        self.assertEqual((len(llamadas), c1, e1), (2, c2, e2))


# =============================================================================== panel: SQLite y nube
class TestAlmacen(unittest.TestCase):
    def test_guarda_los_campos_nuevos_sin_duplicar(self):
        with tempfile.TemporaryDirectory() as t, patch.object(almacen, 'DB', Path(t) / 'c.sqlite3'):
            almacen.iniciar()
            d = validar_lectura(entrada(1, 'wokwi', field1='213', field2='16', field3='2', field5='1'), 'wokwi')
            v0 = almacen.version()
            almacen.agregar_lecturas('wokwi', [d, d])
            fila = almacen.historico('wokwi')
            self.assertEqual(len(fila), 1)
            self.assertEqual({k: fila[0][k] for k in almacen.COLUMNAS_LECTURA},
                             {'glucosa': 213, 'bacterias': 16, 'estado_glucosa_codigo': 2, 'estado_bacterias_codigo': 1,
                              'alerta': 1, 'estado_codigo': 2})
            self.assertEqual(almacen.version() - v0, 1)

    def test_base_vieja_se_archiva_y_se_empieza_otra(self):
        with tempfile.TemporaryDirectory() as t:
            ruta = Path(t) / 'c.sqlite3'
            c = sqlite3.connect(str(ruta))
            c.executescript("CREATE TABLE lecturas(id INTEGER PRIMARY KEY, glucosa INT, zumbador INT, encendido INT);"
                            "INSERT INTO lecturas VALUES(1, 100, 0, 1); PRAGMA user_version=1;")
            c.commit()
            c.close()
            r = almacen.asegurar_esquema(ruta)
            self.assertTrue(r['archivada'] and Path(r['archivada']).exists())
            vieja = sqlite3.connect(r['archivada'])
            self.assertEqual(vieja.execute('SELECT COUNT(*) FROM lecturas').fetchone()[0], 1)   # no se borró nada
            vieja.close()
            nueva = sqlite3.connect(str(ruta))
            columnas = [x[1] for x in nueva.execute('PRAGMA table_info(lecturas)')]
            self.assertEqual(nueva.execute('PRAGMA user_version').fetchone()[0], almacen.VERSION_ESQUEMA)
            nueva.close()
            self.assertTrue(set(almacen.COLUMNAS_LECTURA) <= set(columnas))
            self.assertNotIn('zumbador', columnas)
            self.assertEqual(almacen.asegurar_esquema(ruta), {'archivada': None})   # la segunda vez no hace nada

    def test_canal_reiniciado_abre_una_serie_nueva(self):
        base = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)
        lect = lambda i, s, f='wokwi': validar_lectura(entrada(i, f, (base + timedelta(seconds=s)).isoformat()), f)   # noqa: E731
        with tempfile.TemporaryDirectory() as t, patch.object(almacen, 'DB', Path(t) / 'c.sqlite3'):
            almacen.iniciar()
            self.assertEqual(almacen.agregar_lecturas('wokwi', [lect(i, 30 * i) for i in range(1, 6)])['nuevas'], 5)
            r = almacen.agregar_lecturas('wokwi', [lect(1, 1000), lect(2, 1030)])     # «Clear Channel»
            self.assertEqual((r['nuevas'], r['serie'], r['reiniciado']), (2, 1, True))
            self.assertEqual(len(almacen.historico('wokwi', 100)), 7)

    def test_estado_fuente(self):
        ahora = datetime.now(timezone.utc)
        viva = validar_lectura(entrada(1, 'wokwi', ahora.isoformat()), 'wokwi')
        self.assertEqual(estado_fuente({'configurado': False}, ahora)['estado_conexion'], 'NO_CONFIGURADO')
        self.assertEqual(estado_fuente({'configurado': None}, ahora)['estado_conexion'], 'SIN_DATOS')
        self.assertEqual(estado_fuente({'ultima': viva, 'configurado': True}, ahora)['estado_conexion'], 'EN_LINEA')
        self.assertEqual(estado_fuente({'ultima': viva, 'configurado': True, 'error': 'x'}, ahora)['estado_conexion'], 'NO_VERIFICABLE')


class TestNube(unittest.TestCase):
    def configuracion(self, intervalo=20):
        return {'servidor': {'intervalo_lectura_seg': intervalo, 'caducidad_seg': 135},
                'thingspeak': {'arduino': {'channel_id': 100, 'read_api_key': ''}, 'wokwi': {'channel_id': 101, 'read_api_key': ''}}}

    def test_obtener_y_modo_ligero(self):
        c = LectorThingSpeak(self.configuracion())
        viva = validar_lectura(entrada(1, 'wokwi'), 'wokwi')
        c.estado['wokwi'] = {'ultima': viva, 'historial': [viva], 'error': None, 'configurado': True}
        c.estado['arduino'] = {'ultima': None, 'historial': [], 'error': None, 'configurado': True}
        d = c.obtener('auto', ligero=True)
        self.assertEqual((d['seleccion']['fuente'], d['fuentes']['wokwi']['estado_conexion']), ('wokwi', 'EN_LINEA'))
        self.assertNotIn('historial', d['fuentes']['wokwi'])

    def test_limites_de_lectura(self):
        self.assertEqual(nube.MAX_RESULTADOS, 8000)
        self.assertEqual(LectorThingSpeak(self.configuracion(5)).intervalo, 15)   # nunca menos de 15 s

    def test_failover_arduino_wokwi_arduino(self):
        c = LectorThingSpeak(self.configuracion())
        ahora = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)

        def poner(fuente, hace):
            r = validar_lectura(entrada(1, fuente, (ahora - timedelta(seconds=hace)).isoformat()), fuente)
            c.estado[fuente] = {'ultima': r, 'historial': [r], 'error': None, 'configurado': True}
        elegida = lambda: c.obtener()['seleccion']['fuente']   # noqa: E731
        with patch.object(LectorThingSpeak, '_utc_now', staticmethod(lambda: ahora)):
            poner('arduino', 20)
            poner('wokwi', 10)
            self.assertEqual(elegida(), 'arduino')
            poner('arduino', 136)
            self.assertEqual(elegida(), 'wokwi')
            poner('arduino', 5)
            self.assertEqual(elegida(), 'arduino')
            poner('arduino', 500)
            poner('wokwi', 140)
            self.assertEqual(elegida(), 'ninguna')

    def test_reloj_desfasado(self):
        c, pc = LectorThingSpeak(self.configuracion()), datetime(2026, 12, 5, 12, 2, 0, tzinfo=timezone.utc)
        with patch.object(LectorThingSpeak, '_utc_now', staticmethod(lambda: pc)):
            c._comparar_reloj('Sat, 05 Dec 2026 12:00:00 GMT')
            self.assertEqual((c.estado_reloj()['desfase_seg'], c.estado_reloj()['fuera_de_hora']), (120.0, True))


class TestApiHttp(unittest.TestCase):   # servidor real en un puerto libre, base de datos temporal
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.parche = patch.object(almacen, 'DB', Path(cls.tmp.name) / 'c.sqlite3')
        cls.parche.start()
        almacen.iniciar()
        base = datetime.now(timezone.utc)
        almacen.agregar_lecturas('wokwi', [validar_lectura(entrada(i, 'wokwi', (base + timedelta(seconds=30 * i)).isoformat()), 'wokwi')
                                           for i in range(1, 4)])
        config = {'servidor': {'host': '127.0.0.1', 'puerto': 0, 'intervalo_lectura_seg': 20, 'caducidad_seg': 135},
                  'thingspeak': {'arduino': {'channel_id': 0, 'read_api_key': ''}, 'wokwi': {'channel_id': 0, 'read_api_key': ''}}}
        cls.http = inicio.crear_servidor(config, LectorThingSpeak(config))   # sin sondeo: no sale a Internet
        cls.http.RequestHandlerClass.log_message = lambda *a: None
        cls.base = 'http://127.0.0.1:{}'.format(cls.http.server_address[1])
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.parche.stop()
        cls.tmp.cleanup()

    def pedir(self, ruta, cabeceras=None):
        try:
            with urlopen(Request(self.base + ruta, headers=cabeceras or {}), timeout=5) as r:
                return r.status, dict(r.headers), r.read()
        except HTTPError as e:
            try:
                return e.code, dict(e.headers), e.read()
            finally:
                e.close()

    def test_rutas_responden(self):
        for ruta in ('/', '/style.css', '/app.js', '/api/estado', '/api/historial?fuente=wokwi', '/api/eventos',
                     '/api/exportar.csv', '/api/salud'):
            self.assertEqual(self.pedir(ruta)[0], 200, ruta)
        self.assertEqual(self.pedir('/config.local.json')[0], 404)

    def test_csv_con_los_campos_nuevos(self):
        codigo, cabeceras, cuerpo = self.pedir('/api/exportar.csv?fuente=wokwi')
        texto = cuerpo.decode('utf-8-sig')
        self.assertIn('bloodtek_wokwi_', cabeceras['Content-Disposition'])
        self.assertEqual(texto.splitlines()[0].split(','), ['fuente_id', 'fecha_utc', 'glucosa', 'bacterias', 'estado_glucosa_codigo',
                                                           'estado_bacterias_codigo', 'alerta', 'estado_codigo', 'entry_id'])
        self.assertEqual(len(texto.splitlines()), 4)

    def test_analisis_con_etag_y_304(self):
        for ruta in ('/api/analisis', '/api/histograma', '/api/dispersion', '/api/comparativa'):
            codigo, cabeceras, _ = self.pedir(ruta + '?fuente=wokwi&limite=100')
            self.assertEqual(codigo, 200, ruta)
            self.assertEqual(self.pedir(ruta + '?fuente=wokwi&limite=100', {'If-None-Match': cabeceras['ETag']})[0], 304, ruta)
        self.assertEqual(self.pedir('/api/histograma?fuente=otra')[0], 400)


class TestFrontend(unittest.TestCase):   # comprobaciones estáticas de web/ (sin navegador)
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / 'web' / 'index.html').read_text(encoding='utf-8')
        cls.js = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8')
        cls.ids = re.findall(r'\bid="([^"]+)"', cls.html)

    def test_ids_del_js_existen_y_son_unicos(self):
        usados = set()
        for patron in (r"\$\('([\w-]+)'\)", r"setText\('([\w-]+)'\s*[,)]", r"banner\('([\w-]+)'\s*,"):
            usados |= set(re.findall(patron, self.js))
        self.assertEqual(sorted(usados - set(self.ids)), [])
        self.assertEqual(sorted({i for i in self.ids if self.ids.count(i) > 1}), [])

    def test_endpoints_del_frontend_existen(self):
        rutas = set(re.findall(r"'(/api/[a-z.]+)'", self.js))
        servidor = set(inicio.VISTAS_ANALISIS) | {'/api/estado', '/api/historial', '/api/eventos', '/api/exportar.csv', '/api/salud'}
        self.assertTrue(rutas)
        self.assertEqual(sorted(rutas - servidor), [])

    def test_sin_esp01_ni_campos_viejos(self):
        html = re.sub(r'<!--.*?-->', '', self.html, flags=re.S)
        js = sin_comentarios_c(self.js)
        for texto in (html, js):
            self.assertNotIn('ESP-01', texto)
            self.assertNotRegex(texto.lower(), r'infecc|zumbador|led_codigo')
        self.assertIn("const NOMBRE_WOKWI = 'Wokwi (ESP32 simulado)';", self.js)
        self.assertIn("const ESTADOS = ['NORMAL', 'ALERTA', 'CRITICO'];", self.js)
        self.assertNotIn('seg-apagado', html)


# =============================================================================== formato JSON y umbrales
class TestFormatoJson(unittest.TestCase):
    def test_linea_valida_y_lineas_de_texto(self):
        texto = linea_valida()
        self.assertEqual(json.loads(texto)['estado_glucosa'], 'alto')
        lect = datos.interpretar_linea(texto + '\r\n')
        self.assertEqual(list(lect), list(datos.CLAVES))
        self.assertEqual((lect['alerta'], lect['estado_general'], lect['led_activo']), (True, 'critico', 'rojo'))
        for aviso in ('[INFO] RAM libre: 455 bytes', '[WARN] algo', '', 'DATA,40,0,-1,2,3,0,1,1'):
            self.assertIsNone(datos.interpretar_linea(aviso))

    def test_lineas_malas_dan_value_error(self):
        malas = [linea_valida()[:60], '{', '{}', '{"glucosa":', linea_valida(glucosa=999), linea_valida(glucosa='213'),
                 linea_valida(alerta=1), linea_valida(alerta=False), linea_valida(estado_glucosa='normal'),
                 linea_valida(estado_general='normal'), linea_valida(led_activo='verde'), linea_valida(dispositivo='otro'),
                 linea_valida(seq=0), linea_valida(pulsaciones=-1), '{' + 'x' * 500 + '}',
                 json.dumps({k: v for k, v in json.loads(linea_valida()).items() if k != 'alerta'})]
        for mala in malas:
            with self.assertRaises(ValueError, msg=mala[:80]):
                datos.interpretar_linea(mala)

    def test_umbrales_en_los_bordes(self):
        self.assertEqual([datos.nivel_glucosa(g) for g in (69, 70, 140, 141)], ['bajo', 'normal', 'normal', 'alto'])
        self.assertEqual([datos.nivel_bacterias(b) for b in (39, 40)], ['normal', 'alto'])
        self.assertEqual([datos.estado_general(g, 20) for g in (59, 60, 70, 140, 180, 181)],
                         ['critico', 'alerta', 'normal', 'normal', 'alerta', 'critico'])
        self.assertEqual([datos.estado_general(100, b) for b in (39, 40, 69, 70)], ['normal', 'alerta', 'alerta', 'critico'])
        self.assertEqual((datos.glucosa_desde_adc(0), datos.glucosa_desde_adc(1023), datos.glucosa_desde_adc(146),
                          datos.glucosa_desde_adc(147)), (40, 250, 69, 70))
        self.assertEqual((datos.bacterias_desde_adc(0), datos.bacterias_desde_adc(1023)), (0, 100))
        apagado = datos.construir_lectura('bloodtek-uno', 1, 30, 250, 100, False)
        self.assertEqual((apagado['alerta'], apagado['estado_general'], apagado['led_activo']), (False, 'apagado', 'ninguno'))

    def test_campos_thingspeak(self):
        lect = datos.interpretar_linea(linea_valida())
        self.assertEqual(datos.campos_thingspeak(lect), {'field1': 213, 'field2': 16, 'field3': 2, 'field4': 1, 'field5': 1})
        lect = datos.construir_lectura('bloodtek-uno', 1, 30, 50, 40, True)
        self.assertEqual(datos.campos_thingspeak(lect), {'field1': 50, 'field2': 40, 'field3': 0, 'field4': 2, 'field5': 1})
        # lo que manda el puente lo acepta el panel (mismas reglas en los dos extremos)
        for g in (40, 69, 70, 140, 141, 250):
            for b in (0, 39, 40, 100):
                campos = datos.campos_thingspeak(datos.construir_lectura('bloodtek-uno', 1, 30, g, b, True))
                feed = dict({k: str(v) for k, v in campos.items()}, entry_id=1, created_at='2026-12-05T12:00:00Z')
                self.assertEqual(validar_lectura(feed, 'arduino')['glucosa'], g)


# =============================================================================== archivos locales
class TestArchivosLocales(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.avisos = []

    def tearDown(self):
        self.tmp.cleanup()

    def test_json_atomico_y_estado_corrupto(self):
        ruta = self.dir / 'estado.json'
        datos.guardar_json_atomico(ruta, {'a': 1})
        self.assertEqual(json.loads(ruta.read_text(encoding='utf-8')), {'a': 1})
        self.assertEqual([p.name for p in self.dir.iterdir()], ['estado.json'])   # sin temporales sueltos
        ruta.write_text('{"ultima_lectura": {"gluc', encoding='utf-8')            # dañado (corte de luz)
        estado = datos.EstadoLocal(ruta, 'prueba', self.avisos.append)
        self.assertIsNone(estado.datos['ultima_lectura'])
        self.assertTrue(any('dañado' in a for a in self.avisos))
        self.assertEqual(len(list(self.dir.glob('estado.json.corrupto-*'))), 1)
        lect = datos.interpretar_linea(linea_valida())
        estado.lectura_valida(lect, datos.ahora_utc())
        estado.contar('publicadas_thingspeak')
        self.assertTrue(estado.guardar())
        de_nuevo = datos.EstadoLocal(ruta, 'prueba', self.avisos.append)            # el siguiente arranque
        self.assertEqual(de_nuevo.datos['ultima_lectura'], lect)                    # formato JSON de la sección 2.2
        self.assertEqual(de_nuevo.datos['contadores'], {'lecturas_validas': 1, 'publicadas_thingspeak': 1})

    def test_historial_cabecera_bloqueo_y_otra_version(self):
        ruta = self.dir / 'historial.csv'
        ruta.write_text('recibido_utc,dispositivo,glucosa,zumbador\n', encoding='utf-8')   # de la versión anterior
        h = datos.Historial(ruta, self.avisos.append)
        lect = datos.interpretar_linea(linea_valida())
        self.assertTrue(h.agregar(lect, datos.ahora_utc()))
        self.assertEqual(len(list(self.dir.glob('historial_antiguo_*.csv'))), 1)
        with patch('builtins.open', side_effect=PermissionError('abierto en Excel')):
            self.assertFalse(h.agregar(lect, datos.ahora_utc()))
            self.assertFalse(h.agregar(lect, datos.ahora_utc()))
        self.assertEqual(len(h.pendientes), 2)
        self.assertEqual(sum('Excel' in a for a in self.avisos), 1)                 # se avisa una sola vez
        self.assertTrue(h.vaciar())                                                  # Excel cerrado
        texto = ruta.read_text(encoding='utf-8-sig')
        filas = list(csv.DictReader(io.StringIO(texto)))
        self.assertEqual(texto.splitlines()[0], ','.join(datos.COLUMNAS_CSV))
        self.assertEqual(len(filas), 3)
        self.assertEqual((filas[0]['alerta'], filas[0]['encendido']), ('1', '1'))
        self.assertTrue(ruta.read_bytes().startswith(b'\xef\xbb\xbf'))               # BOM: Excel ve bien los textos

    def test_exportar_copia_solo_filas_validas(self):
        ruta = self.dir / 'historial.csv'
        h = datos.Historial(ruta, self.avisos.append)
        h.agregar(datos.interpretar_linea(linea_valida()), datos.ahora_utc())
        with open(ruta, 'a', encoding='utf-8', newline='') as f:
            f.write('2026-12-05T10:00:00Z,bloodtek-uno,99,30,999,16,alto,normal,1,critico,rojo,1,0\n')   # glucosa imposible
        copiadas, malas = datos.exportar_csv(ruta, self.dir / 'copia.csv')
        self.assertEqual((copiadas, malas), (1, 1))
        with self.assertRaises(FileNotFoundError):
            datos.exportar_csv(self.dir / 'no_existe.csv', self.dir / 'x.csv')


# =============================================================================== puente USB
class RespuestaFalsa:
    def __init__(self, codigo, cuerpo):
        self.status_code, self.text = codigo, cuerpo


class SesionFalsa:
    """Imita requests.Session: guarda lo enviado y devuelve las respuestas de la lista."""
    def __init__(self, *respuestas):
        self.respuestas, self.enviados = list(respuestas), []

    def post(self, url, data, timeout):
        self.enviados.append((url, dict(data), timeout))
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class ErrorRed(Exception):
    pass


class RelojFalso:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


class TestPuente(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.log = []
        self.reloj = RelojFalso()

    def tearDown(self):
        self.tmp.cleanup()

    def puente(self, sesion, clave='ABCDEFGHIJKLMNOP'):
        estado = datos.EstadoLocal(self.dir / 'estado.json', 'prueba', lambda t: self.log.append(('WARN', t)))
        historial = datos.Historial(self.dir / 'historial.csv', lambda t: self.log.append(('WARN', t)))
        return puente_usb.Puente(clave, estado, historial, sesion, errores_red=(ErrorRed,), reloj=self.reloj,
                                 reloj_pared=lambda: 1.7e9 + self.reloj.t, log=lambda n, t: self.log.append((n, t)))

    def filas_csv(self):
        with open(self.dir / 'historial.csv', encoding='utf-8-sig', newline='') as f:
            return list(csv.DictReader(f))

    def test_publica_los_cinco_campos_y_guarda_siempre(self):
        sesion = SesionFalsa(RespuestaFalsa(200, '57'))
        p = self.puente(sesion)
        self.assertEqual(p.procesar_linea(linea_valida() + '\r\n'), 'publicada')
        url, enviado, timeout = sesion.enviados[0]
        self.assertEqual((url, timeout), ('https://api.thingspeak.com/update', 10))
        self.assertEqual(enviado, {'api_key': 'ABCDEFGHIJKLMNOP', 'field1': 213, 'field2': 16, 'field3': 2, 'field4': 1, 'field5': 1})
        estado = json.loads((self.dir / 'estado.json').read_text(encoding='utf-8'))
        self.assertEqual((estado['ultimo_envio_thingspeak']['entry_id'], estado['contadores']['publicadas_thingspeak']), (57, 1))
        self.assertNotIn('ABCDEFGHIJKLMNOP', (self.dir / 'estado.json').read_text(encoding='utf-8'))   # la clave nunca se guarda
        self.assertEqual(len(self.filas_csv()), 1)

    def test_cero_o_codigo_distinto_de_200_es_fallo(self):
        sesion = SesionFalsa(RespuestaFalsa(200, '0'), RespuestaFalsa(400, '-1'), RespuestaFalsa(200, '<html>'))
        p = self.puente(sesion)
        for _ in range(3):
            self.assertEqual(p.procesar_linea(linea_valida()), 'rechazada')
            self.reloj.t += 30
        self.assertEqual(len(self.filas_csv()), 3)                  # aunque falle la nube, se guardó en el PC
        self.assertTrue(any('NO guardó' in t for n, t in self.log if n == 'WARN'))

    def test_sin_internet_registra_y_sigue(self):
        p = self.puente(SesionFalsa(ErrorRed('sin red'), RespuestaFalsa(200, '3')))
        self.assertEqual(p.procesar_linea(linea_valida()), 'sin_red')
        self.reloj.t += 30
        self.assertEqual(p.procesar_linea(linea_valida()), 'publicada')
        self.assertTrue(any(n == 'ERROR' and 'Sin conexión' in t for n, t in self.log))

    def test_dos_envios_en_menos_de_15_s(self):
        sesion = SesionFalsa(RespuestaFalsa(200, '1'), RespuestaFalsa(200, '2'))
        p = self.puente(sesion)
        self.assertEqual(p.procesar_linea(linea_valida()), 'publicada')
        self.reloj.t += 5
        self.assertEqual(p.procesar_linea(linea_valida()), 'omitida')
        self.reloj.t += 10                                           # 15 s justos desde el primero
        self.assertEqual(p.procesar_linea(linea_valida()), 'publicada')
        self.assertEqual(len(sesion.enviados), 2)
        self.assertEqual(len(self.filas_csv()), 3)                  # la omitida también quedó en el PC

    def test_los_15_s_se_respetan_tras_reiniciar_el_puente(self):
        self.puente(SesionFalsa(RespuestaFalsa(200, '1'))).procesar_linea(linea_valida())
        self.reloj.t += 4
        sesion = SesionFalsa(RespuestaFalsa(200, '2'))
        p = self.puente(sesion)                                      # se reinició: lee estado.json
        self.assertEqual(p.procesar_linea(linea_valida()), 'omitida')
        self.reloj.t += 11
        self.assertEqual(p.procesar_linea(linea_valida()), 'publicada')

    def test_json_corrupto_y_avisos_no_detienen(self):
        p = self.puente(SesionFalsa(RespuestaFalsa(200, '9')))
        for mala in ('{"glucosa":', linea_valida(glucosa=999), '{' * 3):
            self.assertEqual(p.procesar_linea(mala), 'descartada')
        self.assertEqual(p.procesar_linea('DATA,40,0,-1,2,3,0,1,1'), 'aviso')
        self.assertEqual(p.procesar_linea('DATA,41,0,-1,2,3,0,1,1'), 'aviso')
        self.assertEqual(sum('firmware viejo' in t for n, t in self.log), 1)   # el aviso sale una sola vez
        self.assertEqual(p.procesar_linea('[INFO] RAM libre: 455 bytes'), 'aviso')
        self.assertEqual(p.procesar_linea(linea_valida()), 'publicada')         # y sigue funcionando
        estado = json.loads((self.dir / 'estado.json').read_text(encoding='utf-8'))
        self.assertEqual(estado['contadores']['lineas_descartadas'], 3)

    def test_casos_que_solo_se_guardan_en_el_pc(self):
        sesion = SesionFalsa()
        p = self.puente(sesion)
        apagado = datos.a_linea_json(datos.construir_lectura('bloodtek-uno', 2, 60, 100, 20, False, 1))
        wokwi = datos.a_linea_json(datos.construir_lectura('bloodtek-wokwi', 3, 90, 100, 20, True))
        self.assertEqual(p.procesar_linea(apagado), 'local')
        self.assertEqual(p.procesar_linea(wokwi), 'local')
        self.assertEqual(self.puente(sesion, clave=None).procesar_linea(linea_valida()), 'local')   # sin clave en .env
        self.assertEqual(sesion.enviados, [])
        self.assertEqual(len(self.filas_csv()), 3)

    def test_detecta_el_unico_arduino(self):
        Puerto = type('Puerto', (), {})

        def puerto(dev, vid=None, desc=''):
            x = Puerto()
            x.device, x.vid, x.description = dev, vid, desc
            return x
        self.assertEqual(puente_usb.elegir_puerto([puerto('/dev/ttyS0', None, 'n/a'), puerto('/dev/ttyACM0', 0x2341)]), '/dev/ttyACM0')
        self.assertEqual(puente_usb.elegir_puerto([puerto('COM3', 0x1A86, 'USB-SERIAL CH340')]), 'COM3')
        self.assertIsNone(puente_usb.elegir_puerto([puerto('COM3', 0x2341), puerto('COM4', 0x2341)]))   # dos placas: hay que elegir
        self.assertIsNone(puente_usb.elegir_puerto([]))

    @unittest.skipIf(importlib.util.find_spec('dotenv') is None, 'python-dotenv no instalado')
    def test_lee_la_clave_del_env_y_avisa_si_es_env_txt(self):
        limpio = {k: v for k, v in os.environ.items() if k != 'THINGSPEAK_KEY' and not k.startswith('BLOODTEK_')}
        with patch.dict(os.environ, limpio, clear=True):
            env = self.dir / '.env'
            env.write_text('﻿THINGSPEAK_KEY=ABCDEFGHIJKLMNOP\nBLOODTEK_BAUDIOS=abc\n', encoding='utf-8')
            cfg, clave, avisos = puente_usb.cargar_configuracion(env)
            self.assertEqual((clave, cfg['baudios']), ('ABCDEFGHIJKLMNOP', 9600))
            self.assertTrue(any('BLOODTEK_BAUDIOS' in t for n, t in avisos))
        with patch.dict(os.environ, limpio, clear=True):
            env.unlink()
            (self.dir / '.env.txt').write_text('THINGSPEAK_KEY=clave-rara\n', encoding='utf-8')
            cfg, clave, avisos = puente_usb.cargar_configuracion(self.dir / '.env')
            textos = ' '.join(t for n, t in avisos)
            self.assertEqual(clave, 'clave-rara')
            self.assertIn('.env.txt', textos)
            self.assertIn('no parece una Write API Key', textos)
        with patch.dict(os.environ, limpio, clear=True):
            (self.dir / '.env.txt').unlink()
            cfg, clave, avisos = puente_usb.cargar_configuracion(self.dir / '.env')
            self.assertIsNone(clave)

    @unittest.skipIf(puente_usb.requests is None, 'requests no instalado')
    def test_post_real_con_requests_a_un_servidor_local(self):
        recibido = []

        class Manejador(BaseHTTPRequestHandler):
            def do_POST(self):
                cuerpo = self.rfile.read(int(self.headers['Content-Length'])).decode()
                recibido.append((self.path, self.headers['Content-Type'], parse_qs(cuerpo)))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'42')

            def log_message(self, *a):
                pass
        srv = HTTPServer(('127.0.0.1', 0), Manejador)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with patch.object(puente_usb, 'URL_THINGSPEAK', 'http://127.0.0.1:{}/update'.format(srv.server_address[1])), \
                    puente_usb.requests.Session() as sesion:
                entrada_id = puente_usb.publicar({'field1': 100, 'field5': 0}, 'ABCDEFGHIJKLMNOP', sesion)
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(entrada_id, 42)
        ruta, tipo, campos = recibido[0]
        self.assertEqual((ruta, tipo), ('/update', 'application/x-www-form-urlencoded'))
        self.assertEqual(campos, {'field1': ['100'], 'field5': ['0'], 'api_key': ['ABCDEFGHIJKLMNOP']})

    def test_modo_stdin_completo(self):
        entorno = dict(os.environ, BLOODTEK_ESTADO_JSON=str(self.dir / 'e.json'), BLOODTEK_HISTORIAL_CSV=str(self.dir / 'h.csv'))
        entrada_txt = '\n'.join([linea_valida(), '{"roto":', '[INFO] hola', linea_valida(seq=13)]) + '\n'
        r = subprocess.run([sys.executable, str(ROOT / 'puente' / 'puente_usb_thingspeak.py'), '--stdin', '--sin-thingspeak'],
                           input=entrada_txt, capture_output=True, text=True, env=entorno, timeout=60, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('[WARN] Línea descartada', r.stdout)
        self.assertIn('Lecturas guardadas: 2', r.stdout)
        self.assertEqual(json.loads((self.dir / 'e.json').read_text(encoding='utf-8'))['ultima_lectura']['seq'], 13)


# =============================================================================== firmware (Uno y ESP32)
def constantes_c(texto):
    return {n: int(v) for n, v in re.findall(r'const\s+(?:int|uint8_t)\s+(\w+)\s*=\s*(-?\d+)\s*;', texto)}


ARDUINO_FALSO = r'''
#pragma once
#include <cstdint>
#include <string>
#define PROGMEM
class __FlashStringHelper;
#define F(s) (reinterpret_cast<const __FlashStringHelper *>(s))
inline const void *pgm_read_ptr(const void *p) { return *(const void *const *)p; }
struct Print {
  std::string out;
  void print(const __FlashStringHelper *s) { out += reinterpret_cast<const char *>(s); }
  void print(const char *s) { out += s; }
  void print(char c) { out += c; }
  void print(int v) { out += std::to_string(v); }
  void print(unsigned int v) { out += std::to_string(v); }
  void print(long v) { out += std::to_string(v); }
  void print(unsigned long v) { out += std::to_string(v); }
};
'''

PROGRAMA_PRUEBA = r'''
#include <cstdio>
#include "bloodtek_comun.h"
// Rebotes del botón: pulsado de 1000 a 1300 ms con flancos falsos, rebotes al soltar,
// otra pulsación a los 2000 ms y una a 2100 ms (menos de 200 ms suelto: no cuenta).
bool pulsado(unsigned long t) { return (t >= 1000 && t < 1300) || (t >= 2000 && t < 2050) || (t >= 2100 && t < 2150); }
bool flanco(unsigned long t) {
  return t == 1000 || t == 1003 || t == 1007 || t == 1300 || t == 1302 || t == 2000 || t == 2100;
}
int main() {
  for (int adc = 0; adc <= 1023; adc++) std::printf("MAP %d %d %d\n", adc, glucosaDesdeAdc(adc), bacteriasDesdeAdc(adc));
  Print p;
  unsigned long seq = 0;
  for (int g = GLUCOSA_MIN; g <= GLUCOSA_MAX; g++)
    for (int b = BACTERIAS_MIN; b <= BACTERIAS_MAX; b++)
      for (int e = 0; e < 2; e++) {
        seq++;
        Lectura l = {seq, seq * 30UL, g, b, e == 1, (unsigned int)(seq % 7)};
        imprimirJson(p, F("bloodtek-uno"), l);
      }
  std::fputs(p.out.c_str(), stdout);
  Antirrebote boton;
  int aceptadas = 0;
  for (unsigned long t = 0; t < 3000; t++) if (boton.atender(flanco(t), pulsado(t), t)) aceptadas++;
  std::printf("PULSACIONES %d\n", aceptadas);
  return 0;
}
'''


class TestFirmware(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cabecera = CABECERA.read_text(encoding='utf-8')
        cls.uno = MAIN_UNO.read_text(encoding='utf-8')
        cls.esp = SKETCH_ESP32.read_text(encoding='utf-8')
        cls.uno_codigo = sin_comentarios_c(cls.uno)
        cls.esp_codigo = sin_comentarios_c(cls.esp)

    def test_cabecera_comun_identica_en_las_dos_carpetas(self):
        self.assertEqual(CABECERA.read_bytes(), (ROOT / 'wokwi_esp32' / 'bloodtek_comun.h').read_bytes(),
                         'copia firmware_uno/include/bloodtek_comun.h en wokwi_esp32/')
        self.assertIn('#include "bloodtek_comun.h"', self.uno)
        self.assertIn('#include "bloodtek_comun.h"', self.esp)

    def test_mismos_umbrales_y_rangos_que_python(self):
        c = constantes_c(self.cabecera)
        for nombre in ('GLUCOSA_MIN', 'GLUCOSA_MAX', 'BACTERIAS_MIN', 'BACTERIAS_MAX', 'GLU_MIN_NORMAL', 'GLU_MAX_NORMAL',
                       'BAC_ALTO', 'GLU_MIN_ALERTA', 'GLU_MAX_ALERTA', 'BAC_CRITICO', 'ADC_MAX_UNO'):
            self.assertEqual(c[nombre], getattr(datos, nombre), nombre)
        self.assertRegex(self.cabecera, r'ENVIO_MS\s*=\s*30000UL')
        self.assertRegex(self.cabecera, r'ANTIRREBOTE_MS\s*=\s*200UL')
        self.assertEqual([c['NIVEL_BAJO'], c['NIVEL_NORMAL'], c['NIVEL_ALTO']], [datos.NIVELES.index(x) for x in ('bajo', 'normal', 'alto')])

    @unittest.skipIf(shutil.which('g++') is None, 'g++ no instalado')
    def test_cabecera_compilada_da_el_mismo_json_que_python(self):
        with tempfile.TemporaryDirectory() as t:
            carpeta = Path(t)
            (carpeta / 'Arduino.h').write_text(ARDUINO_FALSO, encoding='utf-8')
            shutil.copy(CABECERA, carpeta / 'bloodtek_comun.h')
            (carpeta / 'prueba.cpp').write_text(PROGRAMA_PRUEBA, encoding='utf-8')
            compilar = subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-I', t, '-o', str(carpeta / 'prueba'),
                                       str(carpeta / 'prueba.cpp')], capture_output=True, text=True, timeout=120)
            self.assertEqual(compilar.returncode, 0, compilar.stderr)
            salida = subprocess.run([str(carpeta / 'prueba')], capture_output=True, timeout=60).stdout.decode('utf-8')
        lineas = salida.split('\n')
        mapas = [l.split() for l in lineas if l.startswith('MAP ')]
        self.assertEqual(len(mapas), 1024)
        for _, adc, g, b in mapas:
            self.assertEqual((int(g), int(b)), (datos.glucosa_desde_adc(int(adc)), datos.bacterias_desde_adc(int(adc))), adc)
        jsons = [l for l in lineas if l.startswith('{')]
        self.assertEqual(len(jsons), 211 * 101 * 2)
        self.assertTrue(all(l.endswith('\r') for l in jsons))       # cada objeto termina en \r\n
        seq = 0
        for g in range(40, 251):
            for b in range(0, 101):
                for e in (False, True):
                    seq += 1
                    esperado = datos.construir_lectura('bloodtek-uno', seq, seq * 30, g, b, e, seq % 7)
                    obj = json.loads(jsons[seq - 1])
                    self.assertEqual(obj, esperado, jsons[seq - 1])
                    self.assertEqual(list(obj), list(datos.CLAVES))
        self.assertIn('PULSACIONES 2', salida)                       # 2 pulsaciones reales; los rebotes no cuentan

    def test_uno_pines_interrupcion_y_temporizadores(self):
        for patron in (r'PIN_GLUCOSA\s*=\s*A0', r'PIN_BACTERIAS\s*=\s*A1', r'PIN_LED_ROJO\s*=\s*7', r'PIN_LED_AMARILLO\s*=\s*6',
                       r'PIN_LED_VERDE\s*=\s*5', r'PIN_BOTON\s*=\s*3', r'OLED_DIRECCION\s*=\s*0x3C', r'#include <Arduino\.h>',
                       r'attachInterrupt\(digitalPinToInterrupt\(PIN_BOTON\),\s*alPulsarBoton,\s*FALLING\)',
                       r'pinMode\(PIN_BOTON,\s*INPUT_PULLUP\)', r'imprimirJson\(Serial,\s*F\("bloodtek-uno"\)'):
            self.assertRegex(self.uno_codigo, patron)
        isr = re.search(r'void alPulsarBoton\(\)\s*\{(.*?)\}', self.uno_codigo, re.S).group(1)
        self.assertEqual(isr.strip(), 'flancoBoton = true;')          # la ISR solo levanta la bandera
        self.assertRegex(self.uno_codigo, r'volatile bool flancoBoton')
        self.assertNotRegex(self.uno_codigo, r'\bdelay\s*\(')
        self.assertNotRegex(self.uno_codigo, r'\bString\b')
        self.assertNotRegex(self.uno_codigo, r'ArduinoJson')
        # la RAM se mide después de oled.begin()
        self.assertLess(self.uno_codigo.index('oled.begin('), self.uno_codigo.index('= memoriaLibre();'))
        # en un .cpp cada función se declara antes de usarse (prototipos)
        for funcion in re.findall(r'^(?:void|int|bool)\s+(\w+)\([^;{]*\)\s*\{', self.uno_codigo, re.M):
            if funcion not in ('setup', 'loop'):
                self.assertRegex(self.uno_codigo, r'\b{}\([^)]*\);'.format(funcion), funcion)
        for texto in re.findall(r'Serial\.print(?:ln)?\(\s*"', self.uno_codigo):
            self.fail('texto sin F(): ' + texto)

    def test_esp32_wifi_thingspeak_y_pines_seguros(self):
        for patron in (r'PIN_GLUCOSA\s*=\s*34', r'PIN_BACTERIAS\s*=\s*35', r'analogReadResolution\(12\)', r'>> 2',
                       r'"Wokwi-GUEST"', r'WIFI_CANAL\s*=\s*6', r'WiFi\.begin\(WIFI_RED,\s*WIFI_CLAVE,\s*WIFI_CANAL\)',
                       r'"http://api\.thingspeak\.com/update"', r'MIN_ENTRE_ENVIOS_MS\s*=\s*15000UL', r'#include "secrets\.h"',
                       r'attachInterrupt\(digitalPinToInterrupt\(PIN_BOTON\),\s*alPulsarBoton,\s*FALLING\)',
                       r'imprimirJson\(Serial,\s*F\("bloodtek-wokwi"\)', r'PIN_SDA\s*=\s*21', r'PIN_SCL\s*=\s*22',
                       r'field1=%d&field2=%d&field3=%u&field4=%u&field5=%d'):
            self.assertRegex(self.esp_codigo, patron)
        pines = {n: int(v) for n, v in re.findall(r'const uint8_t (PIN_\w+)\s*=\s*(\d+);', self.esp_codigo)}
        for nombre in ('PIN_LED_ROJO', 'PIN_LED_AMARILLO', 'PIN_LED_VERDE', 'PIN_BOTON'):
            self.assertNotIn(pines[nombre], (0, 2, 12, 15) + tuple(range(34, 40)), nombre)
        self.assertNotRegex(self.esp_codigo, r'\bdelay\s*\(\s*\d{3,}')     # nada de delay() largos
        self.assertNotRegex(self.esp_codigo, r'while\s*\(\s*WiFi\.status\(\)')   # Wi-Fi sin bloquear

    def test_sin_infeccion_ni_esp01_en_el_codigo_nuevo(self):
        for carpeta in ('firmware_uno', 'wokwi_esp32', 'puente', 'simulacion'):
            for ruta in (ROOT / carpeta).rglob('*'):
                if ruta.is_file() and '.pio' not in ruta.parts and ruta.suffix in ('.h', '.cpp', '.ino', '.py', '.json', '.ini', '.txt'):
                    texto = ruta.read_text(encoding='utf-8').lower()
                    self.assertNotRegex(texto, r'infecc', ruta)

    def test_platformio_y_librerias(self):
        ini = (ROOT / 'firmware_uno' / 'platformio.ini').read_text(encoding='utf-8')
        for patron in (r'board\s*=\s*uno', r'framework\s*=\s*arduino', r'monitor_speed\s*=\s*9600',
                       r'adafruit/Adafruit SSD1306', r'adafruit/Adafruit GFX Library'):
            self.assertRegex(ini, patron)
        librerias = (ROOT / 'wokwi_esp32' / 'libraries.txt').read_text(encoding='utf-8').splitlines()
        self.assertEqual([l for l in librerias if l and not l.startswith('#')], ['Adafruit SSD1306', 'Adafruit GFX Library'])


# =============================================================================== diagrama de Wokwi
class TestDiagramaWokwi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = json.loads(DIAGRAMA.read_text(encoding='utf-8'))
        cls.partes = {p['id']: p for p in cls.d['parts']}
        padre = {}

        def raiz(x):
            padre.setdefault(x, x)
            while padre[x] != x:
                padre[x] = padre[padre[x]]
                x = padre[x]
            return x

        def unir(a, b):
            padre[raiz(a)] = raiz(b)
        for origen, destino, *_ in cls.d['connections']:
            unir(origen, destino)
        unir('esp:GND.1', 'esp:GND.2')                     # unidas dentro de la placa
        for p in cls.d['parts']:
            if p['type'] == 'wokwi-pushbutton':            # cada contacto une sus patas izquierda y derecha
                unir(p['id'] + ':1.l', p['id'] + ':1.r')
                unir(p['id'] + ':2.l', p['id'] + ':2.r')
        cls.raiz = staticmethod(raiz)

    def mismo(self, a, b):
        return self.raiz(a) == self.raiz(b)

    def test_placa_y_potenciometros_en_adc1_a_3v3(self):
        self.assertEqual(self.partes['esp']['type'], 'wokwi-esp32-devkit-v1')
        for pot, pin in (('potGlucosa', 'esp:D34'), ('potBacterias', 'esp:D35')):
            self.assertEqual(self.partes[pot]['type'], 'wokwi-potentiometer')
            self.assertTrue(self.mismo(pot + ':SIG', pin), pot)
            self.assertTrue(self.mismo(pot + ':VCC', 'esp:3V3'), pot)
            self.assertFalse(self.mismo(pot + ':VCC', 'esp:VIN'), pot + ' a 5 V')
            self.assertTrue(self.mismo(pot + ':GND', 'esp:GND.1'), pot)
        self.assertFalse(self.mismo('esp:3V3', 'esp:GND.1'))

    def test_leds_con_220_ohm_y_pines_del_sketch(self):
        sketch = sin_comentarios_c(SKETCH_ESP32.read_text(encoding='utf-8'))
        pines = {n: int(v) for n, v in re.findall(r'const uint8_t (PIN_\w+)\s*=\s*(\d+);', sketch)}
        for led, color, constante in (('ledRojo', 'red', 'PIN_LED_ROJO'), ('ledAmarillo', 'yellow', 'PIN_LED_AMARILLO'),
                                      ('ledVerde', 'green', 'PIN_LED_VERDE')):
            self.assertEqual(self.partes[led]['attrs']['color'], color)
            resistencias = [p for p in self.partes.values() if p['type'] == 'wokwi-resistor'
                            and (self.mismo(p['id'] + ':1', led + ':A') or self.mismo(p['id'] + ':2', led + ':A'))]
            self.assertEqual(len(resistencias), 1, led)
            r = resistencias[0]
            self.assertEqual(r['attrs']['value'], '220')
            otra = r['id'] + (':2' if self.mismo(r['id'] + ':1', led + ':A') else ':1')
            self.assertTrue(self.mismo(otra, 'esp:D{}'.format(pines[constante])), led)
            self.assertTrue(self.mismo(led + ':C', 'esp:GND.2'), led)

    def test_boton_y_oled(self):
        sketch = sin_comentarios_c(SKETCH_ESP32.read_text(encoding='utf-8'))
        boton = int(re.search(r'PIN_BOTON\s*=\s*(\d+)', sketch).group(1))
        self.assertTrue(self.mismo('boton:1.r', 'esp:D{}'.format(boton)))
        self.assertTrue(self.mismo('boton:2.r', 'esp:GND.1'))
        self.assertFalse(self.mismo('boton:1.l', 'boton:2.l'))
        self.assertEqual(self.partes['oled']['type'], 'board-ssd1306')
        for pin_oled, pin_esp in (('SDA', 'D21'), ('SCL', 'D22'), ('VCC', '3V3'), ('GND', 'GND.1')):
            self.assertTrue(self.mismo('oled:' + pin_oled, 'esp:' + pin_esp), pin_oled)

    def test_etiquetas_y_cables_ortogonales(self):
        textos = [p['attrs']['text'] for p in self.d['parts'] if p['type'] == 'wokwi-text']
        componentes = [p for p in self.d['parts'] if p['type'] not in ('wokwi-text',)]
        self.assertGreaterEqual(len(textos), len(componentes) - 3)    # cada componente con su rótulo (las R: «220 Ω»)
        for nombre in ('Glucosa GPIO34', 'Bacterias GPIO35', 'LED rojo GPIO25', 'LED amarillo GPIO26', 'LED verde GPIO27',
                       'Botón GPIO13', 'OLED SSD1306 0x3C', 'ESP32 DevKit v1'):
            self.assertIn(nombre, textos)
        for conexion in self.d['connections']:
            for paso in conexion[3]:
                self.assertRegex(paso, r'^[hv]-?\d+(\.\d+)?$|^\*$', conexion[:2])


# =============================================================================== simulador
class TestSimulador(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sim = cargar_modulo('simulador_bloodtek', ROOT / 'simulacion' / 'simulador.py')

    def test_solo_biblioteca_estandar(self):
        texto = (ROOT / 'simulacion' / 'simulador.py').read_text(encoding='utf-8')
        importados = set(re.findall(r'^\s*(?:import|from)\s+(\w+)', texto, re.M))
        self.assertTrue(importados <= {'argparse', 'json', 'os', 'random', 'sys', 'time', 'pathlib', 'bloodtek_datos'}, importados)
        texto_datos = (ROOT / 'puente' / 'bloodtek_datos.py').read_text(encoding='utf-8')
        self.assertTrue(set(re.findall(r'^\s*(?:import|from)\s+(\w+)', texto_datos, re.M)) <=
                        {'contextlib', 'csv', 'json', 'os', 'tempfile', 'datetime', 'pathlib'})

    def test_lineas_reproducibles_en_rango(self):
        a = self.sim.SimuladorBloodTek(semilla=7, prob_error=0)
        b = self.sim.SimuladorBloodTek(semilla=7, prob_error=0)
        lineas = [a.siguiente_linea() for _ in range(50)]
        self.assertEqual(lineas, [b.siguiente_linea() for _ in range(50)])
        for linea in lineas:
            lect = a.leer(linea)
            self.assertTrue(40 <= lect['glucosa'] <= 250 and 0 <= lect['bacterias'] <= 100)

    def test_evento_alerta_solo_al_activarse(self):
        s = self.sim.SimuladorBloodTek(semilla=1, prob_error=0)
        vistas = []
        s.al_activarse_alerta(lambda lect: vistas.append(lect['seq']))
        linea = lambda seq, g, b: datos.a_linea_json(datos.construir_lectura('bloodtek-sim', seq, seq * 30, g, b, True))   # noqa: E731
        for seq, (g, b) in enumerate([(100, 20), (150, 20), (160, 20), (100, 20), (100, 45)], 1):
            s.leer(linea(seq, g, b))
        self.assertEqual(vistas, [2, 5])

    def test_manejador_que_falla_no_detiene(self):
        s = self.sim.SimuladorBloodTek(semilla=1, prob_error=0, avisar=lambda t: None)
        s.al_activarse_alerta(lambda lect: (_ for _ in ()).throw(OSError('disco lleno')))
        s.leer(datos.a_linea_json(datos.construir_lectura('bloodtek-sim', 1, 30, 200, 20, True)))   # no lanza

    def test_lineas_danadas_dan_value_error(self):
        s = self.sim.SimuladorBloodTek(semilla=3, prob_error=1)
        for _ in range(20):
            with self.assertRaises(ValueError):
                s.leer(s.siguiente_linea())
        with self.assertRaises(ValueError):
            self.sim.SimuladorBloodTek(prob_error=2)

    def test_programa_completo(self):
        with tempfile.TemporaryDirectory() as t:
            salida = io.StringIO()
            with contextlib.redirect_stdout(salida):
                codigo = self.sim.main(['--lecturas', '30', '--semilla', '5', '--salida', t, '--exportar'])
            self.assertEqual(codigo, 0)
            texto = salida.getvalue()
            estado = json.loads((Path(t) / 'estado.json').read_text(encoding='utf-8'))
            self.assertEqual(list(estado['ultima_lectura']), list(datos.CLAVES))
            filas = list(csv.DictReader(io.StringIO((Path(t) / 'historial.csv').read_text(encoding='utf-8-sig'))))
            self.assertEqual(len(filas), estado['contadores']['lecturas_validas'])
            self.assertEqual(estado['contadores'].get('lineas_descartadas', 0) + len(filas), 30)
            self.assertIn('[INFO] Exportadas', texto)
            for linea in texto.splitlines():
                self.assertTrue(linea.startswith(('{', '[INFO]', '[WARN]', '[ALERTA]')), linea)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.sim.main(['--lecturas', '0']), 2)


# =============================================================================== seguridad y lanzadores
class TestSeguridadYLanzadores(unittest.TestCase):
    IGNORADOS = ('.env', '.env.txt', 'config.local.json', 'wokwi_esp32/secrets.h')
    CARPETAS_IGNORADAS = ('.venv', '_archivo', 'datos', '.pio', '__pycache__', '.git')

    def test_gitignore_protege_claves_y_datos(self):
        reglas = (ROOT / '.gitignore').read_text(encoding='utf-8').splitlines()
        for regla in ('.env', 'wokwi_esp32/secrets.h', 'config.local.json', 'datos/*', '_archivo/', '.pio/', '.venv/'):
            self.assertIn(regla, reglas)

    def test_ninguna_write_key_en_archivos_versionados(self):
        self.claves = claves_privadas()
        if not self.claves:
            self.skipTest('no hay .env ni secrets.h con una clave: nada que buscar')
        for ruta in ROOT.rglob('*'):
            relativa = ruta.relative_to(ROOT)
            if not ruta.is_file() or relativa.as_posix() in self.IGNORADOS or ruta.suffix in ('.zip', '.png', '.webp', '.sqlite3'):
                continue
            if any(parte in self.CARPETAS_IGNORADAS for parte in relativa.parts):
                continue
            texto = ruta.read_bytes().decode('utf-8', errors='ignore')
            for clave in self.claves:
                self.assertNotIn(clave, texto, relativa)

    def test_plantillas_vacias(self):
        env = (ROOT / '.env.example').read_text(encoding='utf-8')
        self.assertRegex(env, r'(?m)^THINGSPEAK_KEY=$')
        ejemplo = (ROOT / 'wokwi_esp32' / 'secrets.example.h').read_text(encoding='utf-8')
        self.assertIn('#define THINGSPEAK_WRITE_KEY "PEGA_AQUI', ejemplo)

    def test_lanzadores_y_requisitos(self):
        self.assertIn('puente/puente_usb_thingspeak.py', (ROOT / 'iniciar.sh').read_text(encoding='utf-8'))
        bat = (ROOT / 'PUENTE_USB.bat').read_bytes().decode('ascii')               # .bat sin tildes
        self.assertIn('puente\\puente_usb_thingspeak.py', bat)
        self.assertIn('\r\n', bat)
        requisitos = [l.split('>=')[0].strip() for l in (ROOT / 'requirements.txt').read_text(encoding='utf-8').splitlines()
                      if l.strip() and not l.startswith('#')]
        self.assertEqual(requisitos, ['pyserial', 'requests', 'python-dotenv'])


if __name__ == '__main__':
    unittest.main()
