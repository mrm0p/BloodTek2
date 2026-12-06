"""Wi-Fi del simulador Wokwi. Reintentos con limite; no bloquea el dispositivo indefinidamente."""
import network
from time import sleep_ms

intentos=0  # NUEVO: contador para los mensajes de la consola

def conectar_wifi():
    global intentos  # NUEVO
    wifi=network.WLAN(network.STA_IF)
    wifi.active(True)
    if wifi.isconnected():
        return True
    intentos+=1  # NUEVO
    print('[WIFI] Intento {} de conexion a Wokwi-GUEST'.format(intentos))  # NUEVO
    try:
        try:  # NUEVO: limpia un intento anterior que quedo a medias ("Wifi Internal Error" en ESP32)
            wifi.disconnect()  # NUEVO
        except OSError:  # NUEVO
            pass  # NUEVO
        wifi.connect('Wokwi-GUEST','')
        for _ in range(30):
            if wifi.isconnected():
                print('[WIFI] Conectado',wifi.ifconfig()[0]);return True
            sleep_ms(300)
    except OSError as e:
        print('[WIFI] Error:',e)
    print('[WIFI] Sin conexion; reintento posterior')
    return False
