# Auditoría de BloodTek antes de conectar ThingSpeak

> **Nota posterior (5-dic-2026, NUEVO):** este reporte describe el proyecto **antes** de los cambios del 5 de diciembre. Después se corrigieron M1 (un sondeo fallido ya no quita el Arduino), M2 (caducidad de 135 s), M3 (edades con la hora de ThingSpeak y aviso del reloj del PC), M4 (columna `serie` cuando se vacía un canal) y B6. M5 dejó de aplicar: la simulación ESP32 + MicroPython se retiró. Además se quitó «Infección» (field3 sin uso), Wokwi pasó a ser un Uno + ESP-01 simulado (en Wokwi el ESP-01 no se simula, así que no publica), el Uno manda una línea JSON por USB con `USAR_ESP01 0` (B3 ya no ocurre) y el puente guarda las lecturas en `datos/`. M6 sigue abierto.

Fecha: 2026-12-05 · Tipo: solo lectura (no se modificó ningún archivo del proyecto; este reporte es lo único creado) · Sin conexión a ThingSpeak ni a Internet.

> Nota de contexto: la caché local (`database/bloodtek_cache.sqlite3`) ya tiene 10 lecturas del canal Arduino y 5 del canal Wokwi del 2026-12-01, y 20 eventos del servidor del 4 y 5 de diciembre. O sea, el servidor ya consultó ThingSpeak antes; lo que falta es que los equipos publiquen de verdad.

---

## 1. Veredicto

**✅ Listo para conectar.**

No hay ningún hallazgo Crítico ni Alto: los 8 campos coinciden en las cuatro partes (Uno, puente USB, Wokwi y servidor), no hay claves expuestas y el panel aguanta datos vacíos, N/D y el servidor caído sin errores.

Hay **6 hallazgos Medios**. Ninguno impide conectar, pero tres de ellos (M1, M2, M3) hacen que el panel **salte a Wokwi o diga «Sin datos» cuando el Arduino sí está funcionando**, y eso confunde en una demostración.

M2 se arregla sin tocar código: cambia `caducidad_seg` a 135 en `config.local.json`. Antes de conectar solo te falta poner las Write API Keys en el `.ino` y en `wokwi/main.py` (ver checklist).

---

## 2. Tabla resumen

| ID | Severidad | Componente | Archivo:línea | Problema en una línea | Estado |
|---|---|---|---|---|---|
| M1 | Medio | Servidor | `servidor/logica.py:101-105` | Un solo sondeo fallido de ThingSpeak quita el Arduino de la pantalla con un aviso falso | Confirmado |
| M2 | Medio | Arduino / puente / servidor | `arduino/…/BloodTek_Uno_ThingSpeak.ino:43` | Un envío fallido (reintento de 60 s) puede pasar de 105 s y saltar a Wokwi | Confirmado |
| M3 | Medio | Servidor | `servidor/logica.py:76-77` | Si el reloj del PC va adelantado más de ~50 s, las fuentes salen «Sin datos» | Confirmado |
| M4 | Medio | Servidor (SQLite) | `database/schema.sql:20` | Si vacías o cambias un canal, las primeras lecturas nuevas se descartan como duplicadas | Confirmado |
| M5 | Medio | Wokwi | `wokwi/main.py:123` | La petición HTTP no tiene tiempo límite: puede quedarse colgada | Posible |
| M6 | Medio | Documentación ESP-01 | `README.md:97` | Faltan CH_PD/EN a 3,3 V, los valores del divisor y cómo poner el ESP-01 a 9600 | Confirmado |
| B1 | Bajo | Arduino | `…Uno_ThingSpeak.ino:217-224` | El lector de la respuesta no entiende «Transfer-Encoding: chunked» | Posible |
| B2 | Bajo | Arduino / Wokwi | `…Uno_ThingSpeak.ino:265` | La Write Key viaja por HTTP sin cifrar | Confirmado |
| B3 | Bajo | Arduino | `…Uno_ThingSpeak.ino:162` | Mientras conecta o envía (hasta ~25 s) el botón y la OLED no responden | Confirmado |
| B4 | Bajo | Todos / docs | `README_PRIMERO.md:37` | field7 «Entero creciente» se reinicia en cada arranque y nadie lo usa | Confirmado |
| B5 | Bajo | Panel | `web/app.js:17` | Chart.js y las fuentes vienen de Internet: sin red no hay gráficos | Confirmado |
| B6 | Bajo | Panel | `web/app.js:820` | Al caducar la fuente aparece «— s desde la última lectura» | Confirmado |

Totales: **0 Críticos · 0 Altos · 6 Medios · 6 Bajos.**

---

## 3. Detalle de cada hallazgo

### M1 · Un solo sondeo fallido quita el Arduino de la pantalla (Medio · Confirmado)

**Qué pasa.** Si una consulta a ThingSpeak falla (por ejemplo, un *timeout*), el servidor marca esa fuente como `NO_VERIFICABLE`. La lógica de elección solo acepta fuentes `EN_LINEA` o `APAGADO`. Por eso, durante ~20 s:
- el panel pasa a Wokwi o a «Sin fuente activa», aunque la última lectura del Arduino tenga pocos segundos;
- aparece el aviso «Arduino lleva más de 105 s sin publicar», que es falso.

En la siguiente consulta correcta vuelve al Arduino con otro aviso.

**Por qué importa.** Pasa a menudo. Tu caché registra **10 errores sueltos** de consulta entre el 2026-12-04 16:37 y el 2026-12-05 04:17 UTC, todos recuperados a los 20–60 s («handshake timed out», «Temporary failure in name resolution», «read operation timed out»). Cada uno produce un cambio de fuente falso.

**Evidencia.**
```python
# servidor/logica.py:80-81
elif d.get('error') and d.get('configurado'):
    conexion = 'NO_VERIFICABLE'
# servidor/logica.py:101-105
if a['estado_conexion'] == 'EN_LINEA': return a
if w['estado_conexion'] == 'EN_LINEA': return w
...
return {'fuente':'ninguna','estado_conexion':'SIN_DATOS', ...}
```
```js
// web/app.js:663
if (ahora === 'wokwi') toast('warn', 'Se muestra el respaldo Wokwi', `Arduino lleva más de ${estado.caducidad} s sin publicar.`);
```
Reproducido: con una lectura del Arduino de hace 20 s y `error` en la fuente, `elegir_fuente()` devuelve `ninguna / SIN_DATOS`.

Además, la corrección de `servidor/nube.py:244` (que pone `NO_VERIFICABLE` a la fuente elegida) nunca actúa en modo automático, porque una fuente con error ya no se elige.

**Cómo arreglarlo (propuesta).** En `elegir_fuente()`, que una fuente `NO_VERIFICABLE` cuya última lectura en caché aún no caducó (edad ≤ 105 s) se siga eligiendo. Se mostraría con la insignia «Error de red», sin cambiar de fuente. Así funciona la «caché» que promete el comentario de `nube.py:188`.

Ojo: la prueba `test_error_nube_no_marca_online` (`tests/test_sistema.py:57`) exige hoy el comportamiento contrario, así que habría que actualizarla.

**Cómo comprobarlo.** Añade una prueba: Arduino con lectura de hace 20 s y `error='timeout'` → la fuente elegida debe ser `arduino` con `estado_conexion='NO_VERIFICABLE'`. En el panel no debería aparecer el aviso de cambio a Wokwi.

---

### M2 · Un envío fallido puede pasar de los 105 s (Medio · Confirmado)

**Qué pasa.** Tras un envío fallido, el Uno espera **60 s** para reintentar, y lo mismo hace el puente USB. Las cuentas:
- última lectura buena en t0;
- el envío de t0+30 falla. Si falla por «No confirmado», tarda unos 17 s, por la espera de 12 s de la confirmación;
- el siguiente intento llega en t0+107 s.

Para entonces la lectura de t0 ya tiene más de 105 s y el panel salta a Wokwi, aunque el Arduino solo perdió un envío. Si el fallo es instantáneo, el siguiente intento llega en t0+90 s. Solo quedan 15 s de margen, menos que el sondeo de 20 s, así que también puede saltar.

**Por qué importa.** Basta un fallo de Wi-Fi para que el panel cambie de fuente y avise. En la demostración parece que el equipo se cayó.

**Evidencia.**
```cpp
// BloodTek_Uno_ThingSpeak.ino:43 y :324
const unsigned long REINTENTO_MS = 60000UL;
proximoEnvio=millis()+(ok?ENVIO_MS:REINTENTO_MS);
```
```python
# herramientas/puente_usb_thingspeak.py:135
proximo=time.monotonic()+60
# inicio.py:26 → 'caducidad_seg': 105
```
Reproducido: un fallo que tarda 17 s deja la siguiente lectura en t0+107 s, más que los 105 s de caducidad.

**Cómo arreglarlo (propuesta).** La opción más simple no toca código: en `config.local.json` pon `"caducidad_seg": 135` (30 s de envío + 60 s de reintento + 20 s de sondeo + ~25 s de margen). Después cambia «105 s» por «135 s» en `README.md:110,124`, `GUIA_ARRANQUE.md:103`, `PRUEBAS_Y_EVIDENCIAS.md:9` y la guía `.docx`.

Bajar el reintento a 30 s también lo arreglaría, pero toca el `.ino`, que es zona congelada.

**Cómo comprobarlo.** Con Arduino y Wokwi publicando, apaga el Wi-Fi del ESP-01 durante un envío (o desconecta el cable USB con el puente unos 40 s). El panel no debe cambiar a Wokwi si el siguiente envío llega bien.

---

### M3 · Reloj del PC adelantado → «Sin datos» (Medio · Confirmado)

**Qué pasa.** La «edad» de una lectura se calcula así: **hora del PC − hora de ThingSpeak (`created_at`)**. Si el reloj del PC va adelantado, todas las lecturas parecen más viejas:
- con +60 s, una lectura de 40 s parece de 100 s, al borde de la caducidad;
- con +120 s, ninguna fuente sale nunca «En línea».

Si el reloj va atrasado, el `max(0, …)` lo tapa, pero el salto a Wokwi tarda más de 105 s.

**Por qué importa.** Los PC de laboratorio a veces no sincronizan la hora (sin Internet al arrancar, o la BIOS con la pila gastada). El síntoma, «Sin datos recientes» con todo funcionando, es muy difícil de diagnosticar.

**Evidencia.**
```python
# servidor/logica.py:76-77
fecha = datetime.fromisoformat(ultima['fecha_utc'].replace('Z','+00:00'))
edad = max(0, round((ahora-fecha).total_seconds()))
```
Reproducido: lectura de hace 40 s y reloj +120 s → `{'estado_conexion': 'SIN_DATOS', 'edad_seg': 160}`.

**Cómo arreglarlo (propuesta).** Hay dos opciones:
- **Avisar:** comparar la cabecera `Date` de la respuesta de ThingSpeak con la hora del PC en cada sondeo. Si difieren más de ~10 s, mostrarlo en `/api/salud` y en el panel.
- **Compensar:** restar esa diferencia al calcular la edad.

**Cómo comprobarlo.** En `/api/salud` aparecería un campo con el desfase. Para probarlo, adelanta 2 minutos el reloj del PC: el panel debería avisar o, si compensa, seguir «En línea».

---

### M4 · Si vacías o cambias un canal, se pierden lecturas (Medio · Confirmado)

**Qué pasa.** La caché identifica cada lectura por `(fuente, entry_id)`. Si haces «Clear Channel» en ThingSpeak o pones otro `channel_id` en la configuración, los `entry_id` vuelven a empezar en 1. Las lecturas nuevas con números que ya estaban en la caché se **descartan en silencio** como duplicadas. Además, el historial mezcla las lecturas viejas con las nuevas.

**Por qué importa.** Tu caché ya tiene entry_id 1–10 (Arduino) y 1–5 (Wokwi) del 1 de diciembre. Si limpias los canales antes de la presentación, las primeras 10 lecturas del Arduino y 5 de Wokwi no entrarán en Histogramas, Dispersión, Comparativa ni Exportar. El Resumen sí las muestra, porque lee de la memoria y no de SQLite.

**Evidencia.**
```sql
-- database/schema.sql:20
UNIQUE(fuente_id, entry_id)
```
```python
# servidor/almacen.py:56
c.execute('''INSERT OR IGNORE INTO lecturas(...
```
Reproducido en una base temporal: 5 lecturas viejas (entry 1–5) + 7 nuevas tras vaciar (entry 1–7) → **solo se guardaron 2 de las 7 nuevas**.

**Cómo arreglarlo (propuesta).**
- **Ahora, sin código:** si vacías un canal o cambias de canal, detén `inicio.py` y **renombra o borra** `database/bloodtek_cache.sqlite3` (se vuelve a crear sola).
- **En código:** guardar también el `channel_id` en la clave, o, cuando ThingSpeak devuelva como última entrada un `entry_id` menor que el mayor ya guardado, avisar y vaciar las lecturas de esa fuente.

**Cómo comprobarlo.** Tras vaciar un canal y publicar 3 lecturas, `/api/salud` debe contar esas 3 lecturas nuevas y la Exportación debe mostrarlas.

---

### M5 · Wokwi: petición HTTP sin tiempo límite (Medio · Posible)

**Qué pasa.** `requests.get()` se llama sin `timeout`. Si ThingSpeak o la red de Wokwi se quedan sin responder, el bucle del ESP32 puede quedarse esperando sin límite: no se actualizan los LED, la OLED ni el zumbador, y no se envía nada más. Al Arduino y al servidor sí se les puso tiempo límite.

**Por qué importa.** Wokwi es el respaldo. Si se cuelga, el panel termina en «Sin datos» sin ningún aviso en la consola de Wokwi.

**Evidencia.**
```python
# wokwi/main.py:123
response=requests.get(url,headers={'Connection':'close'})
```
Es «Posible» porque no se pudo ejecutar en Wokwi sin Internet. Depende de la versión de `urequests` que use Wokwi; la de micropython-lib acepta `timeout=`.

**Cómo arreglarlo (propuesta).** `requests.get(url, headers=…, timeout=10)`. Si esa versión no acepta `timeout`, capturar el `TypeError` y llamar sin él. La URL no cambia, así que la prueba de contrato de la URL sigue valiendo.

**Cómo comprobarlo.** En Wokwi, con la simulación corriendo, debe aparecer `[THINGSPEAK] Error de red: …` en ≤ 10 s si se corta la red. No debe quedarse callado.

---

### M6 · Documentación del ESP-01 incompleta (Medio · Confirmado)

**Qué pasa.** La documentación sí avisa de lo importante, y el código y los tres documentos dicen lo mismo: fuente externa de 3,3 V y ≥ 500 mA, GND común y divisor en D11 → RX. Pero **faltan** tres cosas:
1. que **CH_PD/EN** del ESP-01 debe ir a 3,3 V (sin eso el módulo no arranca y el Uno dice «No responde AT»);
2. los **valores del divisor**, por ejemplo 1 kΩ de D11 a RX y 2 kΩ de RX a GND (≈ 3,3 V);
3. **cómo pasar el ESP-01 a 9600 baudios** (muchos vienen a 115200), por ejemplo con `AT+UART_DEF=9600,8,1,0,0` desde un adaptador USB-serie.

**Por qué importa.** Sin estos datos, quien monte el circuito por primera vez puede conectar el RX sin divisor o con valores equivocados, que es un riesgo para el ESP-01. O puede pasar horas con «No responde AT».

**Evidencia.**
```text
README.md:97  … **GND común** y un **divisor de tensión** en D11 → RX.
README_PRIMERO.md:63  ESP-01 TX→D10 y D11→divisor de nivel→RX ESP-01; GND común. ESP-01 requiere firmware AT a 9600 baudios.
```
Una búsqueda de «CH_PD», «EN», «kΩ» y «resistencia» en los `.md` no encuentra nada.

**Cómo arreglarlo (propuesta).** Añadir a `README_PRIMERO.md`, sección del Arduino, una tabla de conexiones del ESP-01 con sus 8 pines (VCC, GND, CH_PD/EN, RST, TX, RX, GPIO0, GPIO2), los valores del divisor y el comando para fijar 9600. Opcional: un condensador de 100–470 µF entre 3,3 V y GND junto al módulo.

**Cómo comprobarlo.** Antes de conectar el ESP-01 al Uno, mide con el multímetro la tensión en el punto medio del divisor con D11 en alto: debe dar ≈ 3,2–3,4 V.

---

### B1 · La confirmación del Uno no entiende respuestas «chunked» (Bajo · Posible)

**Qué pasa.** El Uno toma como `entry_id` los primeros dígitos que llegan después de las cabeceras HTTP. Si ThingSpeak respondiera con `Transfer-Encoding: chunked`, lo primero sería el **tamaño del trozo**, no el número de entrada. Por ejemplo, ante un rechazo (`0`), llegaría «1\r\n0\r\n…» y el Uno leería «1» y lo daría por guardado.

**Por qué importa.** Poco: solo afectaría al mensaje del Monitor Serie y a la secuencia; los datos de ThingSpeak no cambian. Es «Posible» porque no se pudo ver una respuesta real sin Internet.

**Evidencia.**
```cpp
// …Uno_ThingSpeak.ino:218-223
if(ch>='0' && ch<='9'){ if(bn<sizeof(body)-1)body[bn++]=ch; }
else if(bn>0) { long id=atol(body); … resultado=(status200 && id>0)?1:0; }
```

**Cómo comprobarlo a mano (no hace falta arreglar si cuadra).** Cuando el ESP-01 publique, compara el `[THINGSPEAK] entry_id=` del Monitor Serie con el número de la última entrada en ThingSpeak. Si coinciden, la respuesta no es *chunked* y no hay nada que hacer.

---

### B2 · La Write Key viaja sin cifrar (Bajo · Confirmado)

**Qué pasa.** El Uno se conecta por HTTP al puerto 80 y Wokwi usa `http://`. La clave de escritura va en la URL sin cifrar. El puente USB y el servidor sí usan HTTPS.

**Por qué importa.** En una red Wi-Fi compartida, alguien podría ver la clave y escribir datos falsos en tu canal. En un proyecto educativo es aceptable, porque el ESP-01 con firmware AT apenas soporta HTTPS.

**Evidencia.** `…Uno_ThingSpeak.ino:265` `AT+CIPSTART="TCP","api.thingspeak.com",80` · `wokwi/main.py:21` `HOST = 'http://api.thingspeak.com/update'`.

**Propuesta.** En Wokwi se puede pasar a `https://` (MicroPython lo soporta). Si alguna vez sospechas que la clave se filtró, genera una nueva en ThingSpeak («Generate New Write API Key»).

---

### B3 · El Uno se queda «congelado» mientras conecta o envía (Bajo · Confirmado)

**Qué pasa.** `conectarESP()` puede esperar hasta 25 s y `enviarThingSpeak()` hasta ~26 s (9,5 + 4,5 + 12). Durante ese tiempo no se lee el botón ni se refresca la OLED.

**Por qué importa.** Si pulsas el botón justo entonces, no hace nada. No afecta a los datos.

**Evidencia.** `…ino:162` `esperarRespuesta("OK","FAIL",25000)` · `…ino:266-271` (9500, 4500 y 12000 ms).

**Propuesta.** Documentarlo («si el botón no responde, espera a que termine el envío»). Reescribirlo sin bloqueos sería un cambio grande en zona congelada y no compensa.

---

### B4 · field7 «Secuencia» no es creciente (Bajo · Confirmado)

**Qué pasa.** La documentación dice «Entero creciente», pero el valor se reinicia en cada arranque:
- el puente empieza en 1 (`puente_usb_thingspeak.py:108`);
- Wokwi empieza en 0 (`wokwi/main.py:53`);
- el Uno empieza en 0 tras cada reinicio (`…ino:53`).

Además, ninguna parte del servidor ni del panel la usa: los duplicados se detectan por `entry_id`, no por la secuencia.

No hay riesgo de desbordamiento: el Uno la guarda en `unsigned long` (hasta 4 294 967 295, no 32 767) y el servidor acepta hasta 2 147 483 647.

**Evidencia.** `README_PRIMERO.md:37` `| field7 | Secuencia | Entero creciente | Sí | Sí |`.

**Propuesta.** Cambiar la documentación a «Contador de envíos confirmados desde el último arranque». No hay que tocar el código.

---

### B5 · Chart.js y las fuentes tipográficas vienen de Internet (Bajo · Confirmado)

**Qué pasa.** Chart.js 4.4.9 se descarga de jsDelivr al abrir una pestaña con gráficos, y las fuentes Inter y JetBrains Mono vienen de Google Fonts.

**Por qué importa.** Sin Internet:
- no hay gráficos en Histogramas, Dispersión ni Comparativa;
- el panel lo maneja bien: avisa «No se pudieron cargar los gráficos» y reintenta;
- el Resumen y Exportar funcionan;
- las fuentes se sustituyen por las del sistema.

**Evidencia.** `web/app.js:17` `src: 'https://cdn.jsdelivr.net/npm/chart.js@4.4.9/dist/chart.umd.js'` (con hash SRI en `:18`) · `web/index.html:15` (Google Fonts).

**Propuesta (opcional).** Guardar `chart.umd.js` en `web/` y añadirlo a la lista `ESTATICOS` de `inicio.py`, para que funcione también sin red.

---

### B6 · «— s desde la última lectura» (Bajo · Confirmado)

**Qué pasa.** Cuando la fuente caduca, el valor pasa a «—» pero la unidad se queda como «s desde la última lectura». Se vio en el navegador.

**Evidencia.**
```js
// web/app.js:820
if (e0 === null) { anillo(0, '—', 'Sin fuente activa'); setText('con-edad', '—'); setText('kpi-conexion-valor', '—'); }
```
La unidad solo se cambia en la rama `else` (`app.js:827`).

**Propuesta.** En esa misma línea añadir `setText('kpi-conexion-unidad', 'desde la última lectura');`.

**Comprobar.** Con el panel abierto, deja caducar las dos fuentes: debe verse «— desde la última lectura».

---

## 4. Tabla de campos de ThingSpeak

| Campo | Dato | Unidad | Rango | Uno (Wi-Fi, `.ino:183-189`) | Puente USB (`puente…py:26-38`) | Wokwi (`main.py:104-107`) | Servidor lee (`logica.py:33-40`) | ¿Coincide? |
|---|---|---|---|---|---|---|---|---|
| field1 | Glucosa simulada | mg/dL | 40–250 | `map(A0,0,1023,40,250)` | valida 40–250 | `40 + adc·210//4095` (GPIO34) | 40–250 | ✅ |
| field2 | Bacterias simuladas | % | 0–100 | `map(A1,0,1023,0,100)` | valida 0–100 | `adc·100//4095` (GPIO35) | 0–100 | ✅ |
| field3 | Infección simulada | % | −1 (sin sensor) / 0–100 | siempre `-1` | exige `-1` | 0–100 (GPIO32) | Arduino: exige −1 · Wokwi: 0–100 | ✅ |
| field4 | Estado | código | 0 NORMAL · 1 ALERTA · 2 CRÍTICO · 3 APAGADO | `activo?estado:3` | 0–3 | 0–2 | 0–3 | ✅ |
| field5 | LED | código | 0 apagado · 1 verde · 2 amarillo · 3 rojo | `activo?led:0` (led = estado+1) | exige coherencia con estado | estado+1 | exige coherencia con estado | ✅ |
| field6 | Zumbador | 0/1 | 0–1 | siempre `0` | exige `0` | `1` si CRÍTICO | 0–1 | ✅ |
| field7 | Secuencia | entero | ≥ 0 | `secuencia+1` (unsigned long) | contador propio del puente | `secuencia+1` | 0–2 147 483 647 | ✅ (ver B4) |
| field8 | Encendido | 0/1 | 0–1 | `activo?1:0` | coherente con estado 3 | siempre `1` | APAGADO ⇔ 0 | ✅ |

**Dato inexistente (infección del Uno).**
- Viaja como `-1`, nunca como 0.
- El servidor lo exige para el Arduino (`logica.py:49-50`) y lo excluye de las estadísticas (lo cubre una prueba).
- El panel muestra **«N/D · sin sensor»**, comprobado en el navegador con una lectura de prueba.

**Umbrales** (iguales en todas partes):

| Variable | NORMAL | ALERTA | CRÍTICO | Dónde |
|---|---|---|---|---|
| Glucosa | 70–140 | 60–180 | resto | `.ino:84-85`, `main.py:63-66`, `app.js:32`, `app.js:1011-1012` |
| Bacterias | < 40 | < 70 | ≥ 70 | `.ino:84-85`, `main.py:63-66`, `app.js:33` |
| Infección | < 40 | < 70 | ≥ 70 | solo Wokwi (`main.py:63-66`) y `app.js:34` |

El servidor no reclasifica: guarda el estado que manda cada equipo.

---

## 5. Tiempos y umbrales

| Qué | Valor | Archivo:línea | ¿Coincide con la documentación? |
|---|---|---|---|
| Envío del Uno | 30 s | `.ino:42` | ✅ README:94, GUIA:77 |
| Reintento del Uno tras fallo | 60 s | `.ino:43`, `.ino:324` | ✅ (ver M2) |
| Envío de Wokwi | 30 s | `wokwi/main.py:19` | ✅ GUIA:73 |
| Reintento de Wokwi | 60 s | `wokwi/main.py:20` | ✅ README_PRIMERO:56 |
| Intervalo mínimo del puente | 30 s | `puente…py:22` | ✅ README:89 |
| Reintento del puente | 60 s | `puente…py:135` | — (no documentado) |
| Límite de ThingSpeak gratis | ≥ 15 s | — | ✅ ninguna fuente baja de 30 s, ni reintentando |
| Sondeo del servidor | 20 s (mínimo 15) | `inicio.py:26`, `nube.py:133`, `config.local.json` | ✅ README:5, README_PRIMERO:16 |
| Caducidad → Wokwi | 105 s (mínimo 45) | `inicio.py:26`, `nube.py:134` | ✅ README:110,124 · GUIA:103 (ver M2) |
| Refresco del Resumen | 5 s | `app.js:20` | ✅ (sin cifra en los docs; el banner dice «cada 5 s», `app.js:606`) |
| Serie USB del Uno | 9600 bd | `.ino:295` | ✅ README:94, README_PRIMERO:65 |
| Puente USB | 9600 bd (por defecto) | `puente…py:86` | ✅ mismo valor que el Uno |
| SoftwareSerial ↔ ESP-01 | 9600 bd | `.ino:40` | ✅ README_PRIMERO:63 |
| Timeout HTTP del servidor | 15 s | `nube.py:151` | — |
| Timeout HTTP del puente | 12 s | `puente…py:49` | — |
| Timeout de `comprobar_canales` | 10 s | `comprobar_canales.py:22` | — |
| Timeout HTTP de Wokwi | **ninguno** | `wokwi/main.py:123` | ❌ (M5) |
| Uno: unirse al Wi-Fi / TCP / CIPSEND / confirmación | 25 / 9,5 / 4,5 / 12 s | `.ino:162,266,269,271` | — |
| Wokwi: espera de Wi-Fi | 30 × 300 ms = 9 s | `wokwi/red.py:21-24` | ✅ |
| Antirrebote del botón | 50 ms | `.ino:106` | — |
| Número de pruebas | 37 | `tests/test_sistema.py` | ✅ README:58, GUIA:54 |

---

## 6. Resultado de las pruebas

| Comando | Resultado |
|---|---|
| `python3 -m unittest discover -s tests -v` | **37 de 37 OK** en 0,56 s (Python 3.14.4). Ninguna falla. Las pruebas usan una base SQLite temporal y no tocan la caché real. |
| `python3 -m py_compile inicio.py servidor/*.py herramientas/*.py tests/test_sistema.py` | OK |
| Análisis de sintaxis como Python 3.9 (`ast.parse(..., feature_version=(3,9))`) + búsqueda de APIs de 3.10+ | Sin problemas. No hay `match`, `X \| Y`, `zip(strict=)`, `datetime.UTC` ni `tomllib`. La regresión está hecha a mano a propósito (`analisis.py:9`). |
| `arduino-cli compile --fqbn arduino:avr:uno --warnings all` (del Arduino IDE 2.3.10, sin red) | Compila **sin avisos en el sketch**. Flash: 17 868 B (55 %). RAM global: 663 B (32 %). La OLED reserva otros 1024 B al arrancar, así que quedan **~361 B** para la pila; el sketch lo imprime como «RAM libre» al iniciar. |

Pruebas extra hechas para esta auditoría, todas en la carpeta temporal y sin Internet:
- **Servidor aislado** (base temporal, canales en 0) + Chrome sin interfaz con Internet bloqueado y Chart.js servido desde una copia local. Su hash coincide con el SRI de `app.js:18`.
  - **Con 0 datos:** las 5 pestañas cargan, 0 errores de JavaScript, sin «NaN», «undefined» ni «Infinity» en pantalla. Exportar muestra el estado vacío y el CSV sale con solo la cabecera (HTTP 200).
  - **Con lecturas del Arduino:** «N/D · sin sensor» en Infección, «En línea», «Fuente: Arduino».
  - **Servidor detenido a mitad:** 0 excepciones; el panel muestra el aviso «No hay conexión con el servidor local…». En la consola solo hay los mensajes previstos `[BloodTek] Falló /api/...`.
  - **Adornos rosados:** las 7 imágenes cargan (HTTP 200) en el tema rosado; en claro y oscuro tienen `display:none` y no se descargan.
- **Rutas peligrosas** (`../config.local.json`, `%2e%2e/…`, `web/../…`) → 404.
- **Puente USB con líneas cortadas o con basura** (`DATA,12`, `DATA,…,1,` o `TA,120,…`) → descartadas sin cerrarse.

**Partes importantes sin ninguna prueba automática:**
- el lector de la confirmación del Uno (`recibirConfirmacion`, `.ino:199-246`);
- que el puente (`publicar`) y Wokwi (`enviar`) traten la respuesta «0» como fallo (el código lo hace bien, pero no hay prueba);
- el comportamiento con error de red de una sola fuente (M1), el reloj desfasado (M3) y el canal vaciado (M4);
- el panel en ejecución: las pruebas de `web/` solo comprueban IDs y rutas, no lo ejecutan.

---

## 7. Lo que está bien (no hay que tocarlo)

- **Contrato de datos:** los 8 campos, rangos, unidades y umbrales coinciden en el Uno, el puente, Wokwi, el servidor y el panel (sección 4).
- **Respuesta «0» de ThingSpeak = fallo** en las tres partes que publican: Uno (`.ino:223`), puente (`puente…py:51-52`) y Wokwi (`main.py:125`).
- **Límite de 15 s respetado** con margen: 30 s normal y 60 s tras un fallo. El botón del Uno solo retrasa el envío, nunca lo adelanta (`.ino:114`).
- **Claves:**
  - las únicas claves reales están en `config.local.json:12` (`EB**************`) y `:16` (`F7**************`), que son las Read Keys, y ese archivo está en `.gitignore`;
  - el `.ino`, `wokwi/main.py` y `arduino/_versiones/` solo tienen marcadores (`PEGA_AQUI_…`);
  - los 3 ZIP de respaldo y la guía `.docx` no contienen claves ni `config.local.json`;
  - la carpeta no es un repositorio git, así que no hay historial que revisar.
- **El puente USB y la clave:**
  - pide la Write Key con `getpass` (no se ve al escribir; `puente…py:105`);
  - no la guarda en disco ni la imprime;
  - los mensajes de error no contienen la URL.
- **La Read Key nunca llega al navegador:** el panel solo habla con `/api/...` del servidor local y los mensajes de error de `/api/estado` no incluyen la URL.
- **Servidor:**
  - escucha en `127.0.0.1` (`config.local.json`) y sirve solo los archivos de la lista blanca `ESTATICOS` (`inicio.py:18-24`);
  - todo el SQL usa parámetros `?`;
  - abre una conexión SQLite por operación con un `RLock` y `busy_timeout`, así que no hay problemas de hilos;
  - con el puerto ocupado da un mensaje claro (`inicio.py:177-179`);
  - si falla la red, guarda un evento y conserva la caché.
- **Arduino Uno:**
  - tiempos con `millis()` a prueba de desbordamiento (`(long)(ahora-proximo)>=0`);
  - todos los textos con `F()` y sin `String`;
  - la petición se escribe por partes, sin búfer de 320 B;
  - promedio de 8 lecturas del ADC;
  - se reconecta tras 3 fallos;
  - no intenta el Wi-Fi si no está configurado.
- **Wokwi:**
  - los pines de `diagram.json` coinciden con `main.py` (34/35/32, 13/12/14, 27, 21/22);
  - los potenciómetros están en ADC1, con `ATTN_11DB`;
  - se conecta a `Wokwi-GUEST` con contraseña vacía, 9 s de espera y reintento cada 60 s;
  - libera la memoria con `gc.collect()` y cierra la respuesta con `response.close()` en un `finally`;
  - sigue funcionando sin OLED.
- **Hora en el panel:** ThingSpeak da UTC con «Z» y el panel lo pasa a hora local con `toLocale…('es-PA')`. El tema se guarda en `localStorage` dentro de `try/catch` (`index.html:22`, `app.js:265`).
- **Lanzadores:** `INICIAR.bat`, `COMPROBAR.bat`, `PUENTE_USB.bat`, `iniciar.sh` y las 4 tareas de `.vscode/tasks.json` existen y apuntan a archivos que existen.

---

## 8. Lo que no se pudo verificar (y cómo hacerlo a mano)

| Qué | Por qué no | Cómo comprobarlo |
|---|---|---|
| Formato real de la respuesta de ThingSpeak al Uno (B1) | Sin Internet | Compara el `entry_id` del Monitor Serie con el del canal. |
| Firmware y velocidad del ESP-01 | Sin hardware | Con el Monitor Serie a 9600, al arrancar no debe salir `[ERROR] [ESP] No responde AT`. |
| Montaje eléctrico del ESP-01 | Sin hardware | Multímetro: 3,3 V en VCC y CH_PD; ≈ 3,3 V en el RX con D11 en alto; GND común con el Uno. |
| Wokwi corriendo de verdad, y si `urequests` acepta `timeout` (M5) | Sin Internet | Ejecuta la simulación y mira que salga `[THINGSPEAK] Guardado entry_id=…` cada 30 s. |
| Python 3.9 real | Solo está instalado 3.14 | En el PC con Windows: `python --version` y luego `python -m unittest discover -s tests -v`. |
| Archivos `.bat` en Windows | Estamos en Linux | Doble clic en `COMPROBAR.bat` en el PC de tu compañero. |
| Que `getpass` oculte la clave en la terminal de VS Code de Windows | Sin Windows | Ejecuta la tarea del puente y comprueba que al pegar no se ve nada. |
| Que la Read Key y el Channel ID sigan siendo válidos | No se debía consultar ThingSpeak | `./iniciar.sh --comprobar` (o `COMPROBAR.bat`): los dos canales deben salir `[OK]`. |
| Hora del PC sincronizada (M3) | — | Compara el reloj del PC con time.is. Una diferencia de ≤ 5 s está bien. |

---

## 9. Checklist final antes de conectar

- [ ] En el `.ino` (líneas 37-39): tu Wi-Fi de **2,4 GHz**, su clave y la **Write Key del canal Arduino**. Súbelo al Uno.
- [ ] En `wokwi/main.py:18`: la **Write Key del canal Wokwi** (es otra clave, no la del Arduino).
- [ ] En `config.local.json`, `"caducidad_seg": 135` (M2) y actualiza el «105 s» de la documentación.
- [ ] Si vas a **vaciar los canales** en ThingSpeak: detén `inicio.py` y renombra `database/bloodtek_cache.sqlite3` (M4).
- [ ] Hora del PC sincronizada (M3).
- [ ] ESP-01: fuente externa de 3,3 V y ≥ 500 mA, GND común, CH_PD/EN a 3,3 V, divisor en D11 → RX medido con el multímetro y firmware a 9600 (M6). Si algo de esto falla, usa el **puente USB** y deja el ESP-01 sin alimentar.
- [ ] **Nunca** el puente USB y el ESP-01 publicando a la vez al canal Arduino.
- [ ] `./iniciar.sh --comprobar` (o `COMPROBAR.bat`): 37 pruebas OK y los dos canales `[OK]`.
- [ ] Arranca `inicio.py` y abre `http://127.0.0.1:8000/api/salud`: el número de lecturas debe subir cada ~30 s.
- [ ] En el panel, «Ambas fuentes»: el Arduino «En línea». Detén el Arduino: a los ~105 s (135 s si aplicaste M2) debe pasar a Wokwi, y volver cuando el Arduino publique otra vez.

---

## 10. Orden recomendado para corregir

1. **M2:** solo configuración y documentación, 5 minutos, y quita la mayoría de los saltos falsos a Wokwi.
2. **M6:** documentación del ESP-01. Es de seguridad del montaje, así que antes de alimentar el módulo.
3. **M4:** de momento, solo el procedimiento de renombrar la caché si vacías los canales; el cambio en el código puede esperar.
4. **M1:** código del servidor + actualizar la prueba `test_error_nube_no_marca_online`.
5. **M5:** una línea en Wokwi (`timeout=10`).
6. **M3:** aviso de desfase del reloj en `/api/salud` y en el panel.
7. **B6, B4:** una línea en `app.js` y una frase en `README_PRIMERO.md`.
8. **B1:** solo si al comprobarlo a mano el `entry_id` no coincide.
9. **B5, B2, B3:** opcionales.
