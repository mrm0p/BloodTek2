# BloodTek — Formato de datos (JSON por serie y campos de ThingSpeak)

<!-- NUEVO (5-dic-2026, cierre del proyecto): sustituye a la línea DATA,... y a la tabla de README_PRIMERO.md (archivado). -->

El firmware del Arduino Uno y el simulador escriben **una línea JSON por
lectura, cada 30 s**, terminada en `\r\n`. Las reglas:

- Solo las líneas de **datos** empiezan por `{`. Los avisos empiezan por `[INFO]`, `[WARN]` o `[ERROR]`
  y el puente no intenta leerlos como JSON.
- Claves en `snake_case`, sin tildes. Los números van **sin comillas**; `true` y `false` sin comillas.
- Las claves salen **siempre en el mismo orden** (el de la tabla).
- Las escribe la función `imprimirJson()` de `bloodtek_comun.h`, campo por campo con `Serial.print` y
  `F()`: no se usa `String` ni ArduinoJson (en el Uno no hay RAM para eso).

## 1. Tabla de claves

La línea vieja era `DATA,glucosa,bacterias,infección,estado,led,zumbador,secuencia,encendido`, por
ejemplo `DATA,40,0,-1,2,3,0,1,1`.

| Col. vieja | Clave JSON | Tipo | Rango | Descripción |
|---|---|---|---|---|
| — (nueva) | `dispositivo` | texto | `bloodtek-uno`, `bloodtek-wokwi`, `bloodtek-sim` | Quién manda la línea. El puente solo publica en el canal 1 las de `bloodtek-uno`. |
| 7 `secuencia` | `seq` | entero | 1 – 4 294 967 295 | Número de la línea desde que arrancó la placa (sube 1 cada 30 s). |
| — (nueva) | `t_s` | entero | 0 – 4 294 967 | Segundos desde que arrancó la placa (`millis()/1000`). |
| 1 `glucosa` | `glucosa` | entero | 40 – 250 | mg/dL, potenciómetro A0 (Uno) o GPIO34 (ESP32 Wokwi). |
| 2 `bacterias` | `bacterias` | entero | 0 – 100 | %, potenciómetro A1 (Uno) o GPIO35 (ESP32). |
| — (nueva) | `estado_glucosa` | texto | `bajo`, `normal`, `alto` | `bajo` < 70; `normal` 70 – 140; `alto` > 140. |
| — (nueva) | `estado_bacterias` | texto | `normal`, `alto` | `normal` < 40; `alto` ≥ 40 (las bacterias nunca son «bajo»). |
| — (nueva) | `alerta` | booleano | `true` / `false` | `true` si el equipo está encendido y glucosa o bacterias no están en «normal». |
| 4 `estado` (0 – 3) | `estado_general` | texto | `normal`, `alerta`, `critico`, `apagado` | Decide el LED (ver regla abajo). |
| 5 `led` (0 – 3) | `led_activo` | texto | `verde`, `amarillo`, `rojo`, `ninguno` | LED encendido: normal → verde, alerta → amarillo, crítico → rojo, apagado → ninguno. |
| 8 `encendido` | `encendido` | booleano | `true` / `false` | Lo cambia el botón D2 del Uno. |
| — (nueva) | `pulsaciones` | entero | 0 – 65 535 (Uno) | Pulsaciones del botón aceptadas tras el antirrebote. |
| 3 `infección` | — | — | — | **Eliminada** (era siempre −1). |
| 6 `zumbador` | — | — | — | **Eliminada** (no hay zumbador; era siempre 0). |

**Estado general** (equipo encendido):

| Estado | Condición |
|---|---|
| `normal` | glucosa 70 – 140 **y** bacterias < 40 |
| `alerta` | no es normal, pero glucosa 60 – 180 **y** bacterias < 70 |
| `critico` | todo lo demás (glucosa < 60 o > 180, o bacterias ≥ 70) |

Los umbrales son **constantes con nombre** y valen lo mismo en todas partes:

| Constante | Valor | Dónde está |
|---|---|---|
| `GLU_MIN_NORMAL` / `GLU_MAX_NORMAL` | 70 / 140 mg/dL | `firmware_uno/include/bloodtek_comun.h` (y las mismas reglas en `wokwi_micropython/main.py`) |
| `BAC_ALTO` | 40 % | y `puente/bloodtek_datos.py` (puente, simulador y panel) |
| `GLU_MIN_ALERTA` / `GLU_MAX_ALERTA` | 60 / 180 mg/dL | |
| `BAC_CRITICO` | 70 % | |

Las pruebas automáticas (`TestFirmware`) comprueban que los números de C++ y de Python coinciden y,
con `g++`, que la cabecera C++ escribe **exactamente** el mismo JSON que Python para las 42 622
combinaciones posibles de glucosa, bacterias y encendido.

## 2. Campos de ThingSpeak (los dos canales)

| Campo | Contenido | Valores |
|---|---|---|
| `field1` | glucosa | 40 – 250 |
| `field2` | bacterias | 0 – 100 |
| `field3` | estado_glucosa | 0 bajo · 1 normal · 2 alto |
| `field4` | estado_bacterias | 0 bajo · 1 normal · 2 alto (en la práctica solo 1 o 2) |
| `field5` | alerta | 0 no · 1 sí |

Canal 1 «BloodTek Arduino» lo escribe el puente USB; canal 2 «BloodTek WOKWI» lo escribe el ESP32
MicroPython de Wokwi, directamente por Wi-Fi y con los mismos 5 campos.
Cuando el equipo está **APAGADO** con el botón, la línea JSON sale igual por serie y se guarda en el
PC, pero **no se publica** (no hay medida que mostrar). El panel rechaza una entrada si `field3`,
`field4` o `field5` no corresponden a `field1` y `field2`.

## 3. Ejemplo de la salida serie del Arduino Uno (9600 baudios)

```text
[INFO] BloodTek Uno: una linea JSON cada 30 s por USB a 9600 baudios.
[INFO] RAM libre: 455 bytes
[INFO] Boton D2: pulsa para APAGAR o ENCENDER. Primera linea JSON en 30 s.
{"dispositivo":"bloodtek-uno","seq":1,"t_s":30,"glucosa":118,"bacterias":22,"estado_glucosa":"normal","estado_bacterias":"normal","alerta":false,"estado_general":"normal","led_activo":"verde","encendido":true,"pulsaciones":0}
{"dispositivo":"bloodtek-uno","seq":2,"t_s":60,"glucosa":152,"bacterias":22,"estado_glucosa":"alto","estado_bacterias":"normal","alerta":true,"estado_general":"alerta","led_activo":"amarillo","encendido":true,"pulsaciones":0}
[INFO] Boton: sistema APAGADO
{"dispositivo":"bloodtek-uno","seq":3,"t_s":90,"glucosa":152,"bacterias":22,"estado_glucosa":"alto","estado_bacterias":"normal","alerta":false,"estado_general":"apagado","led_activo":"ninguno","encendido":false,"pulsaciones":1}
```

Los mensajes del Uno van sin tildes a propósito: así se ven bien en cualquier Monitor Serie.
Si la OLED no responde sale `[ERROR] OLED no responde en 0x3C (revisa SDA=A4, SCL=A5, VCC y GND).`
y el resto sigue funcionando. La cifra de RAM es la medida en el simulador `simavr`; en la placa
puede variar unos bytes.

## 4. Ejemplo de la salida serie del ESP32 en Wokwi (MicroPython)

<!-- NUEVO (6-dic-2026): la versión oficial de Wokwi es MicroPython (wokwi_micropython/main.py). -->

El ESP32 no escribe JSON por serie: publica directamente en el canal 2 y muestra una línea por envío.

```text
[BLOODTEK-WOKWI] ESP32 -> ThingSpeak canal 2, un envio cada 30 s
[WIFI] Intento 1 de conexion a Wokwi-GUEST
[WIFI] Conectado 10.13.37.2
[THINGSPEAK] Guardado entry_id=1 glucosa=103 bacterias=20
[THINGSPEAK] Guardado entry_id=2 glucosa=58 bacterias=47
[THINGSPEAK] Rechazado: 0
[THINGSPEAK] Error de red: [Errno 113] EHOSTUNREACH
[WIFI] Sin conexion
```

- **`Rechazado: 0`:** la clave está mal o se envió antes de que pasaran 15 s.
- **`Sin conexion`:** se reintenta a los 60 s. Mientras tanto, la OLED muestra «SIN WIFI» y los LEDs
  siguen funcionando.
- La IP y los números de entrada dependen de la sesión.
- La infección (GPIO32) solo aparece en la OLED.

## 5. Ejemplo de la salida del puente USB

```text
22:52:41 [INFO] ThingSpeak activado: clave leída del .env; un envío como máximo cada 15 s.
22:52:41 [INFO] Guardando en .../datos/historial.csv y .../datos/estado.json
22:52:41 [INFO] Buscando el Uno en el puerto USB (cierra antes el Monitor Serie).
22:52:42 [INFO] Puerto /dev/ttyACM0 abierto a 9600 baudios. La primera línea JSON llega unos 30 s después (el Uno se reinicia al abrir el puerto).
22:52:44 [UNO] [INFO] RAM libre: 455 bytes
22:53:14 [INFO] #1 glucosa=118 (normal) bacterias=22 (normal) alerta=NO LED=verde
22:53:15 [INFO] ThingSpeak guardó la entrada #1 (field1=118 field2=22 field3=1 field4=1 field5=0)
22:53:44 [WARN] Línea descartada: JSON cortado o mal formado (Expecting value, columna 159)
```

Los avisos del Uno se muestran con el prefijo `[UNO]`. Las líneas `DATA,...` del firmware viejo
generan **un solo** aviso y no se guardan.

## 6. Archivos que guarda el puente en el PC (`datos/`)

| Archivo | Contenido |
|---|---|
| `estado.json` | Última lectura válida (con el formato de la sección 1), hora de recepción, último descarte, último envío a ThingSpeak (sin la clave) y contadores. Se escribe de forma **atómica** (archivo temporal + renombrar). Si está dañado al arrancar, se aparta como `estado.json.corrupto-<fecha>` y se empieza de cero. |
| `historial.csv` | Una fila por lectura válida, con encabezado `recibido_utc,dispositivo,seq,...` (UTF-8 con BOM para que Excel muestre bien las tildes; los booleanos como 0/1). Si está abierto en Excel, las filas esperan en memoria y se escriben al cerrarlo. |
| `exportaciones/` | Copias limpias del historial con `--exportar`. |
| `simulacion/` | Lo mismo, pero del simulador (separado de los datos reales). |
