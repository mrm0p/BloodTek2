"""BloodTek Wokwi ESP32 (MicroPython) -> ThingSpeak canal 2 «BloodTek WOKWI» (ID 3610920).
Proyecto: https://wokwi.com/projects/481988403716087809. GPIO 34 glucosa, 35 bacterias, 32 infeccion
(solo se muestra en la OLED), LED verde 13 / amarillo 12 / rojo 14, zumbador 27, OLED I2C 21/22.
No es un equipo de diagnostico.
"""
# NUEVO (6-dic-2026): version oficial de Wokwi. Publica field1-field5 igual que el canal 1
# NUEVO: (glucosa, bacterias, estado_glucosa, estado_bacterias, alerta). La infeccion no se publica
# NUEVO: ni cuenta para el estado, los LED o el zumbador. Sin sleep largos: todo con ticks_ms.
from machine import Pin, ADC, I2C, PWM
from time import sleep_ms, ticks_ms, ticks_diff
from red import conectar_wifi
import network
import framebuf
import gc  # liberar memoria antes de cada peticion HTTP
try:
    import urequests as requests
except ImportError:
    import requests

# CONFIGURA SOLO ESTA CLAVE DESDE THINGSPEAK > CANAL WOKWI > API KEYS (no la subas a GitHub)
WRITE_API_KEY = 'PEGA_AQUI_WRITE_KEY_CANAL2'  # NUEVO: valor de ejemplo
INTERVALO_MS = 30000          # un envio cada 30 s
REINTENTO_MS = 60000          # tras un fallo de Wi-Fi o de envio se espera 60 s
MIN_ENTRE_ENVIOS_MS = 15000   # NUEVO: limite de ThingSpeak gratis; nunca dos envios mas seguidos
HOST = 'http://api.thingspeak.com/update'

class OLED(framebuf.FrameBuffer):
    def __init__(self, i2c):
        self.i2c=i2c
        self.buffer=bytearray(128*64//8)
        super().__init__(self.buffer,128,64,framebuf.MONO_VLSB)
        cmds=[0xAE,0x20,0x00,0x40,0xA1,0xA8,0x3F,0xC8,
              0xD3,0x00,0xDA,0x12,0xD5,0x80,0xD9,0xF1,
              0xDB,0x30,0x81,0xFF,0xA4,0xA6,0x8D,0x14,0xAF]
        for c in cmds:
            i2c.writeto(0x3C,bytes([0x80,c]))
    def show(self):
        self.i2c.writeto(0x3C,b'\x00\x21\x00\x7F')
        self.i2c.writeto(0x3C,b'\x00\x22\x00\x07')
        self.i2c.writeto(0x3C,b'\x40'+self.buffer)

adc_g=ADC(Pin(34))
adc_b=ADC(Pin(35))
adc_i=ADC(Pin(32))
for sensor in (adc_g,adc_b,adc_i):
    sensor.atten(ADC.ATTN_11DB)
led_v=Pin(13,Pin.OUT)
led_a=Pin(12,Pin.OUT)
led_r=Pin(14,Pin.OUT)
zumbador=PWM(Pin(27),freq=2000,duty=0)
try:  # si la OLED falla, el equipo sigue midiendo y publicando
    oled=OLED(I2C(0,scl=Pin(22),sda=Pin(21)))
except OSError as exc:
    print('[OLED] No disponible, se continua sin pantalla:',exc)
    oled=None
wifi=network.WLAN(network.STA_IF)
proximo_envio=ticks_ms()
ultimo_envio=None   # NUEVO: momento del ultimo intento de envio (para MIN_ENTRE_ENVIOS_MS)
ultima_pantalla=0
inicio_pitido=0     # NUEVO: pitido sin bloquear

def escala(adc,mini,maxi):
    return mini + (adc.read()*(maxi-mini)//4095)

def nivel_glucosa(g):  # NUEVO: field3 -> 0 bajo (<70), 1 normal (70-140), 2 alto (>140)
    return 0 if g < 70 else (2 if g > 140 else 1)  # NUEVO

def nivel_bacterias(b):  # NUEVO: field4 -> 1 normal (<40), 2 alto (>=40); nunca 0
    return 2 if b >= 40 else 1  # NUEVO

def clasificar(g,b):  # NUEVO: solo glucosa y bacterias (la infeccion ya no cuenta)
    if 70<=g<=140 and b<40:  # NUEVO
        return 0  # NORMAL  -> LED verde
    if 60<=g<=180 and b<70:  # NUEVO
        return 1  # ALERTA  -> LED amarillo
    return 2      # CRITICO -> LED rojo + zumbador

def leer_sensores():
    """Glucosa 40-250, bacterias 0-100 e infeccion 0-100 (la infeccion solo se muestra)."""
    return escala(adc_g,40,250), escala(adc_b,0,100), escala(adc_i,0,100)

def actualizar_leds(estado):
    led_v.value(estado==0);led_a.value(estado==1);led_r.value(estado==2)  # solo uno encendido

def actualizar_zumbador(estado,ahora):  # NUEVO: pitido de 80 ms cada 1,5 s solo en CRITICO, sin sleep
    global inicio_pitido  # NUEVO
    if estado!=2:  # NUEVO
        zumbador.duty(0)  # NUEVO: normal y alerta -> silencio
        return  # NUEVO
    if ticks_diff(ahora,inicio_pitido)>=1500:  # NUEVO
        inicio_pitido=ahora  # NUEVO
    zumbador.duty(400 if ticks_diff(ahora,inicio_pitido)<80 else 0)  # NUEVO

def dibujar_oled(g,b,i,estado,ahora):
    """Refresca la pantalla cada 500 ms."""
    global ultima_pantalla
    if oled is None or ticks_diff(ahora,ultima_pantalla)<=500:
        return
    ultima_pantalla=ahora
    try:  # un fallo puntual de I2C no detiene el equipo
        oled.fill(0)
        oled.text('BLOODTEK - WOKWI',0,0)
        oled.text('GLU:{} mg/dL'.format(g),0,12)  # NUEVO: filas mas juntas para que quepa SIN WIFI
        oled.text('BAC:{} %'.format(b),0,22)  # NUEVO
        oled.text('INF:{} %'.format(i),0,32)  # NUEVO
        oled.text(('NORMAL','ALERTA','CRITICO')[estado],0,42)  # NUEVO
        if not wifi.isconnected():  # NUEVO
            oled.text('SIN WIFI',0,54)  # NUEVO
        oled.show()
    except OSError as exc:
        print('[OLED] Error al dibujar:',exc)

def construir_url(g,b):  # NUEVO: solo field1-field5, mismo formato que el canal 1
    eg, eb = nivel_glucosa(g), nivel_bacterias(b)  # NUEVO
    alerta = 1 if (eg != 1 or eb != 1) else 0  # NUEVO
    return '{}?api_key={}&field1={}&field2={}&field3={}&field4={}&field5={}'.format(  # NUEVO
        HOST, WRITE_API_KEY, g, b, eg, eb, alerta)  # NUEVO

def enviar(g,b):  # NUEVO: solo glucosa y bacterias
    global proximo_envio,ultimo_envio  # NUEVO
    if WRITE_API_KEY.startswith('PEGA_AQUI'):
        print('[THINGSPEAK] Configura WRITE_API_KEY del canal Wokwi')
        proximo_envio=ticks_ms()+REINTENTO_MS
        return
    if not wifi.isconnected() and not conectar_wifi():
        print('[WIFI] Sin conexion')  # NUEVO: OLED y LED siguen; se reintenta en REINTENTO_MS
        proximo_envio=ticks_ms()+REINTENTO_MS
        return
    url=construir_url(g,b)  # NUEVO
    ultimo_envio=ticks_ms()  # NUEVO
    response=None
    gc.collect()  # MicroPython fragmenta la RAM tras muchas peticiones
    try:
        try:  # NUEVO: tiempo limite para que una peticion colgada no congele el equipo
            response=requests.get(url,headers={'Connection':'close'},timeout=10)  # NUEVO
        except TypeError:  # NUEVO: versiones de requests sin 'timeout' (falla antes de conectar)
            response=requests.get(url,headers={'Connection':'close'})
        text=response.text.strip()
        if response.status_code==200 and text.isdigit() and text!='0':  # NUEVO: cuerpo numerico distinto de "0"
            print('[THINGSPEAK] Guardado entry_id={} glucosa={} bacterias={}'.format(text,g,b))  # NUEVO
            proximo_envio=ticks_ms()+INTERVALO_MS
        else:
            print('[THINGSPEAK] Rechazado: {}'.format(text[:60]))  # NUEVO
            proximo_envio=ticks_ms()+REINTENTO_MS
    except (OSError,ValueError) as exc:
        print('[THINGSPEAK] Error de red:',exc)
        proximo_envio=ticks_ms()+REINTENTO_MS
    except Exception as exc:  # cualquier otro fallo (respuesta rara, memoria) no debe parar el equipo
        print('[THINGSPEAK] Error inesperado:',type(exc).__name__,exc)
        proximo_envio=ticks_ms()+REINTENTO_MS
    finally:
        if response is not None:
            try: response.close()
            except Exception: pass

def toca_enviar(ahora):  # NUEVO: llego la hora y pasaron al menos 15 s desde el ultimo envio
    if ticks_diff(ahora,proximo_envio)<0:  # NUEVO
        return False  # NUEVO
    return ultimo_envio is None or ticks_diff(ahora,ultimo_envio)>=MIN_ENTRE_ENVIOS_MS  # NUEVO

print('[BLOODTEK-WOKWI] ESP32 -> ThingSpeak canal 2, un envio cada 30 s')  # NUEVO
while True:
    g,b,i=leer_sensores()
    estado=clasificar(g,b)  # NUEVO: sin infeccion
    actualizar_leds(estado)
    ahora=ticks_ms()
    actualizar_zumbador(estado,ahora)  # NUEVO: sin sleep
    dibujar_oled(g,b,i,estado,ahora)
    if toca_enviar(ahora):  # NUEVO
        enviar(g,b)  # NUEVO
    sleep_ms(50)  # NUEVO: pausa corta del bucle (antes 100 ms)
