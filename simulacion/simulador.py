"""BloodTek: simulación en Python de los 2 sensores (Etapa 2 del curso). Solo biblioteca estándar.

ARCHIVO ACTUALIZADO (5-dic-2026, cierre del proyecto). Cambios: usa puente/bloodtek_datos.py (antes
herramientas/), el JSON nuevo (alerta, estado_general, led_activo, pulsaciones; sin «zumbador»), el
evento ahora es la ALERTA (manejar_alerta) y se agregó --prob-error para mostrar el ValueError.

Qué hace:
  - Simula los potenciómetros de glucosa y bacterias con random, en los mismos rangos que la placa
    (ADC 0-1023 -> glucosa 40-250 mg/dL y bacterias 0-100 %), y los clasifica con los MISMOS umbrales
    (están en puente/bloodtek_datos.py; las pruebas comprueban que son los del firmware).
  - Evento: cuando la alerta se ACTIVA (pasa de false a true) llama a los manejadores registrados con
    al_activarse_alerta(). El manejador de este programa es manejar_alerta().
  - Excepciones: a veces genera una línea dañada a propósito (como el ruido en el cable USB). Al leerla,
    interpretar_linea() lanza ValueError: se muestra un [WARN] y la simulación sigue. Los archivos
    (estado.json e historial.csv) capturan OSError: si no se pueden escribir, avisan y la simulación sigue.
  - Guarda el estado en JSON (la última lectura con el formato de los firmwares) y el historial en CSV.

  python simulacion/simulador.py                           20 lecturas, sin esperar
  python simulacion/simulador.py --lecturas 50 --semilla 7  siempre las mismas lecturas
  python simulacion/simulador.py --pausa 30                una cada 30 s, como la placa
  python simulacion/simulador.py --exportar                al final copia el historial a un CSV nuevo

Las líneas JSON salen por pantalla igual que en el Monitor Serie; los avisos ([INFO], [WARN], [ALERTA])
son texto y nunca empiezan por «{». Los archivos van a datos/simulacion/, separados de los del puente.
"""
import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / 'puente'))  # bloodtek_datos.py está en puente/
import bloodtek_datos as datos  # noqa: E402

ADC_MAX = datos.ADC_MAX_UNO     # analogRead() del Uno: 10 bits (0-1023)


class SimuladorBloodTek:
    """Dos «potenciómetros» virtuales que se mueven al azar y un «botón» que a veces apaga o enciende.

    Evento: al_activarse_alerta(funcion) registra funcion(lectura), que se llama cuando la alerta
    se ACTIVA (solo en el cambio de false a true, no en cada lectura que sigue en alerta)."""

    def __init__(self, semilla=None, prob_boton=0.05, prob_salto=0.15, prob_error=0.1,
                 dispositivo='bloodtek-sim', avisar=print):
        for nombre, valor in (('prob_boton', prob_boton), ('prob_salto', prob_salto), ('prob_error', prob_error)):
            if not 0 <= valor <= 1:
                raise ValueError('{} va de 0 a 1 (llegó {})'.format(nombre, valor))
        if dispositivo not in datos.DISPOSITIVOS:
            raise ValueError('dispositivo desconocido: {!r}'.format(dispositivo))
        self.azar = random.Random(semilla)  # con semilla se repite la misma secuencia (pruebas reproducibles)
        self.prob_boton, self.prob_salto, self.prob_error = prob_boton, prob_salto, prob_error
        self.dispositivo, self.avisar = dispositivo, avisar
        self.adc = {'glucosa': self.azar.randint(0, ADC_MAX), 'bacterias': self.azar.randint(0, ADC_MAX)}
        self.encendido = True
        self.pulsaciones = 0
        self.seq = 0
        self._manejadores = []
        self._alerta_anterior = False

    # ---------------------------------------------------------------- evento
    def al_activarse_alerta(self, funcion):
        """Registra un manejador del evento «alerta». Se puede usar como decorador."""
        self._manejadores.append(funcion)
        return funcion

    def _disparar_alerta(self, lectura):
        if lectura['alerta'] and not self._alerta_anterior:
            for funcion in self._manejadores:
                try:
                    funcion(lectura)
                except (ValueError, OSError) as exc:  # un manejador que falla no detiene la simulación
                    self.avisar('[WARN] el manejador {} falló: {}'.format(getattr(funcion, '__name__', funcion), exc))
        self._alerta_anterior = lectura['alerta']

    # ---------------------------------------------------------------- sensores
    def _girar(self, valor):
        if self.azar.random() < self.prob_salto:
            return self.azar.randint(0, ADC_MAX)                         # alguien gira el potenciómetro de golpe
        return min(ADC_MAX, max(0, valor + self.azar.randint(-40, 40)))  # pequeño temblor, como el real

    def _danar(self, linea):
        """Una línea dañada como las que produce el ruido en el cable: cortada, con un valor imposible o
        con un tipo equivocado. Siempre empieza por «{», así que el lector intenta interpretarla."""
        obj = json.loads(linea)
        tipo = self.azar.choice(('cortada', 'rango', 'tipo'))
        if tipo == 'cortada':
            return linea[:self.azar.randint(5, len(linea) - 2)]
        if tipo == 'rango':
            obj['glucosa'] = self.azar.choice((-5, 999))
        else:
            obj['bacterias'] = str(obj['bacterias'])               # "16" entre comillas: debe ser un número
        return datos.a_linea_json(obj)

    def siguiente_linea(self):
        """Avanza 30 s de tiempo simulado y devuelve la línea JSON que mandaría la placa (a veces dañada)."""
        self.seq += 1
        self.adc = {variable: self._girar(valor) for variable, valor in self.adc.items()}
        if self.azar.random() < self.prob_boton:
            self.encendido = not self.encendido                          # como pulsar el botón
            self.pulsaciones += 1
        lectura = datos.construir_lectura(
            self.dispositivo, self.seq, self.seq * datos.ENVIO_SEG,
            datos.glucosa_desde_adc(self.adc['glucosa']), datos.bacterias_desde_adc(self.adc['bacterias']),
            self.encendido, self.pulsaciones)
        linea = datos.a_linea_json(lectura)
        return self._danar(linea) if self.azar.random() < self.prob_error else linea

    def leer(self, linea):
        """Interpreta una línea como lo hace el puente. Lanza ValueError si es inválida; si es válida,
        dispara el evento de alerta y devuelve la lectura."""
        lectura = datos.interpretar_linea(linea)
        if lectura is None:
            raise ValueError('la línea no es de datos (no empieza por «{»)')
        self._disparar_alerta(lectura)
        return lectura


def main(argv=None):
    p = argparse.ArgumentParser(description='Simulador de BloodTek: lecturas JSON como las de la placa')
    p.add_argument('--lecturas', type=int, default=20, help='cuántas lecturas generar (por defecto 20)')
    p.add_argument('--pausa', type=float, default=0, help='segundos entre lecturas (30 = como la placa; por defecto 0)')
    p.add_argument('--semilla', type=int, default=None, help='misma semilla = mismas lecturas (para repetir una prueba)')
    p.add_argument('--prob-boton', type=float, default=0.05, help='probabilidad de pulsar el botón en cada lectura (0 a 1)')
    p.add_argument('--prob-error', type=float, default=0.1, help='probabilidad de una línea dañada (0 a 1; por defecto 0.1)')
    p.add_argument('--dispositivo', default='bloodtek-sim', choices=datos.DISPOSITIVOS,
                   help='nombre en el JSON (bloodtek-uno para probar el puente con --stdin)')
    p.add_argument('--salida', default='datos/simulacion', help='carpeta de estado.json e historial.csv')
    p.add_argument('--exportar', nargs='?', const='', default=None, metavar='ARCHIVO.csv',
                   help='al terminar, copia el historial a un CSV nuevo')
    args = p.parse_args(argv)
    try:                                   # ValueError: opciones imposibles -> mensaje claro, sin traza
        if args.lecturas < 1:
            raise ValueError('--lecturas debe ser 1 o más')
        if args.pausa < 0:
            raise ValueError('--pausa no puede ser negativa')
        sim = SimuladorBloodTek(args.semilla, args.prob_boton, prob_error=args.prob_error, dispositivo=args.dispositivo)
    except ValueError as exc:
        print('[ERROR]', exc)
        return 2
    carpeta = Path(args.salida)
    carpeta = carpeta if carpeta.is_absolute() else RAIZ / carpeta
    avisar = lambda texto: print('[WARN]', texto, flush=True)   # noqa: E731
    estado = datos.EstadoLocal(carpeta / 'estado.json', 'simulador', avisar)  # OSError al leer o guardar: avisa y sigue
    historial = datos.Historial(carpeta / 'historial.csv', avisar)
    alertas = []
    descartadas = 0

    @sim.al_activarse_alerta
    def manejar_alerta(lectura):           # manejador del evento: aviso por pantalla y contador en estado.json
        alertas.append(lectura['seq'])
        estado.contar('alertas_activadas')
        motivos = []
        if lectura['estado_glucosa'] != 'normal':
            motivos.append('glucosa {} ({} mg/dL, normal {}-{})'.format(
                lectura['estado_glucosa'].upper(), lectura['glucosa'], datos.GLU_MIN_NORMAL, datos.GLU_MAX_NORMAL))
        if lectura['estado_bacterias'] != 'normal':
            motivos.append('bacterias ALTAS ({} %, normal < {})'.format(lectura['bacterias'], datos.BAC_ALTO))
        print('[ALERTA] lectura #{}: {}. LED {}.'.format(lectura['seq'], ' y '.join(motivos), lectura['led_activo']), flush=True)

    print('[INFO] {} lecturas de {} (una cada {} s de tiempo simulado). Guardando en {}'.format(
        args.lecturas, sim.dispositivo, datos.ENVIO_SEG, carpeta), flush=True)
    try:
        for i in range(args.lecturas):
            if i and args.pausa:
                time.sleep(args.pausa)
            linea = sim.siguiente_linea()
            print(linea, flush=True)       # lo mismo que se vería en el Monitor Serie
            recibido = datos.ahora_utc()
            try:
                lectura = sim.leer(linea)
            except ValueError as exc:      # lectura inválida: se avisa, se anota y se sigue con la próxima
                print('[WARN] Lectura #{} descartada: {}'.format(sim.seq, exc), flush=True)
                descartadas += 1
                estado.descartada(str(exc), recibido)
                estado.guardar()
                continue
            historial.agregar(lectura, recibido)   # OSError (archivo bloqueado, disco lleno) se maneja dentro
            estado.lectura_valida(lectura, recibido)
            estado.guardar()
    except KeyboardInterrupt:
        print('[INFO] Detenido con Ctrl+C')
    except BrokenPipeError:                 # p. ej. «simulador.py | head -3»: la pantalla se cerró antes
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 1
    historial.vaciar()
    estado.guardar()
    print('[INFO] Fin: {} lecturas generadas, {} descartadas por inválidas, {} alertas activadas. Archivos en {}'.format(
        sim.seq, descartadas, len(alertas), carpeta), flush=True)
    if args.exportar is None:
        return 0
    destino = Path(args.exportar) if args.exportar else carpeta / 'exportaciones' / 'simulacion_{}.csv'.format(
        time.strftime('%Y%m%d_%H%M%S'))
    try:
        copiadas, malas = datos.exportar_csv(historial.ruta, destino)
    except FileNotFoundError:
        print('[WARN] No hay historial que exportar (no se pudo escribir {}).'.format(historial.ruta))
        return 1
    except (OSError, ValueError) as exc:
        print('[ERROR] No se pudo exportar:', exc)
        return 1
    print('[INFO] Exportadas {} lecturas -> {}{}'.format(
        copiadas, destino, ' ({} filas dañadas omitidas)'.format(malas) if malas else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
