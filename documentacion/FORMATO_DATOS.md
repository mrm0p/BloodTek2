# BloodTek — Formato de datos (JSON por serie y campos de ThingSpeak)

<!-- NUEVO (5-dic-2026, cierre del proyecto): sustituye a la línea DATA,... y a la tabla de README_PRIMERO.md (archivado). -->

Los **dos** firmwares (Arduino Uno y ESP32 de Wokwi) y el simulador escriben **una línea JSON por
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
| 1 `glucosa` | `glucosa` | entero | 40 – 250 | mg/dL, potenciómetro A0 (Uno) o GPIO34 (ESP32). |
| 2 `bacterias` | `bacterias` | entero | 0 – 100 | %, potenciómetro A1 (Uno) o GPIO35 (ESP32). |
| — (nueva) | `estado_glucosa` | texto | `bajo`, `normal`, `alto` | `bajo` < 70; `normal` 70 – 140; `alto` > 140. |
| — (nueva) | `estado_bacterias` | texto | `normal`, `alto` | `normal` < 40; `alto` ≥ 40 (las bacterias nunca son «bajo»). |
| — (nueva) | `alerta` | booleano | `true` / `false` | `true` si el equipo está encendido y glucosa o bacterias no están en «normal». |
| 4 `estado` (0 – 3) | `estado_general` | texto | `normal`, `alerta`, `critico`, `apagado` | Decide el LED (ver regla abajo). |
| 5 `led` (0 – 3) | `led_activo` | texto | `verde`, `amarillo`, `rojo`, `ninguno` | LED encendido: normal → verde, alerta → amarillo, crítico → rojo, apagado → ninguno. |
| 8 `encendido` | `encendido` | booleano | `true` / `false` | Lo cambia el botón (D3 en el Uno, GPIO13 en el ESP32). |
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
| `GLU_MIN_NORMAL` / `GLU_MAX_NORMAL` | 70 / 140 mg/dL | `firmware_uno/include/bloodtek_comun.h` (copia idéntica en `wokwi_esp32/`) |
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

Canal 1 «BloodTek Arduino» lo escribe el puente USB; canal 2 «BloodTek Wokwi» lo escribe el ESP32.
Cuando el equipo está **APAGADO** con el botón, la línea JSON sale igual por serie y se guarda en el
PC, pero **no se publica** (no hay medida que mostrar). El panel rechaza una entrada si `field3`,
`field4` o `field5` no corresponden a `field1` y `field2`.

## 3. Ejemplo de la salida serie del Arduino Uno (9600 baudios)

```text
[INFO] BloodTek Uno: una linea JSON cada 30 s por USB a 9600 baudios.
[INFO] RAM libre: 455 bytes
[INFO] Boton D3: pulsa para APAGAR o ENCENDER. Primera linea JSON en 30 s.
{"dispositivo":"bloodtek-uno","seq":1,"t_s":30,"glucosa":118,"bacterias":22,"estado_glucosa":"normal","estado_bacterias":"normal","alerta":false,"estado_general":"normal","led_activo":"verde","encendido":true,"pulsaciones":0}
{"dispositivo":"bloodtek-uno","seq":2,"t_s":60,"glucosa":152,"bacterias":22,"estado_glucosa":"alto","estado_bacterias":"normal","alerta":true,"estado_general":"alerta","led_activo":"amarillo","encendido":true,"pulsaciones":0}
[INFO] Boton: sistema APAGADO
{"dispositivo":"bloodtek-uno","seq":3,"t_s":90,"glucosa":152,"bacterias":22,"estado_glucosa":"alto","estado_bacterias":"normal","alerta":false,"estado_general":"apagado","led_activo":"ninguno","encendido":false,"pulsaciones":1}
```

Los mensajes del Uno van sin tildes a propósito: así se ven bien en cualquier Monitor Serie.
Si la OLED no responde sale `[ERROR] OLED no responde en 0x3C (revisa SDA=A4, SCL=A5, VCC y GND).`
y el resto sigue funcionando. La cifra de RAM es la medida en el simulador `simavr`; en la placa
puede variar unos bytes.

## 4. Ejemplo de la salida serie del ESP32 en Wokwi (115200 baudios)

```text
[INFO] BloodTek Wokwi (ESP32): una linea JSON y un envio a ThingSpeak cada 30 s.
[INFO] Boton GPIO13: APAGAR o ENCENDER. Escribe w para simular la caida del Wi-Fi.
[INFO] Conectando a Wokwi-GUEST...
[INFO] Wi-Fi conectado. IP: 10.13.37.2
{"dispositivo":"bloodtek-wokwi","seq":1,"t_s":30,"glucosa":103,"bacterias":20,"estado_glucosa":"normal","estado_bacterias":"normal","alerta":false,"estado_general":"normal","led_activo":"verde","encendido":true,"pulsaciones":0}
[INFO] ThingSpeak guardo la entrada #1
{"dispositivo":"bloodtek-wokwi","seq":2,"t_s":60,"glucosa":58,"bacterias":47,"estado_glucosa":"bajo","estado_bacterias":"alto","alerta":true,"estado_general":"critico","led_activo":"rojo","encendido":true,"pulsaciones":0}
[INFO] ThingSpeak guardo la entrada #2
[WARN] Prueba: Wi-Fi cortado a proposito (escribe w para devolverlo).
[WARN] Wi-Fi caido: las lecturas siguen por el Monitor Serie y se reintenta solo.
{"dispositivo":"bloodtek-wokwi","seq":3,"t_s":90,"glucosa":58,"bacterias":47,"estado_glucosa":"bajo","estado_bacterias":"alto","alerta":true,"estado_general":"critico","led_activo":"rojo","encendido":true,"pulsaciones":0}
[WARN] Sin Wi-Fi: la lectura no se envia (se intenta con la siguiente).
```

La IP y los números de entrada dependen de la sesión. El ESP32 lee el ADC con 12 bits (0 – 4095) y lo
pasa a la escala del Uno con `>> 2` (0 – 1023), así un mismo giro del potenciómetro da el mismo
valor en las dos placas.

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
