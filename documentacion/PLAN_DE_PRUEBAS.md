# BloodTek — Plan de pruebas y lista de capturas

<!-- NUEVO (5-dic-2026, cierre del proyecto): sustituye a PRUEBAS_Y_EVIDENCIAS.md (archivado en _archivo/cierre_20261205/). -->

Cada prueba indica **dónde** se hace (Uno = Arduino físico; Wokwi = ESP32 en wokwi.com; PC) y la
**prueba automática** de `tests/test_sistema.py` que comprueba la misma regla sin placa ni Internet.
Para las pruebas del puente sin Arduino se puede usar el modo `--stdin` (se pegan líneas a mano).

> Las pruebas marcadas con **☁** escriben de verdad en un canal de ThingSpeak. Hazlas con la clave
> del canal que toca y cuenta con que esos puntos quedan en el histórico.

## 1. Pruebas

| ID | Escenario | Pasos | Resultado esperado | Prueba automática |
|---|---|---|---|---|
| T01 | Potenciómetros en 0 | Uno y Wokwi: gira los dos potenciómetros del todo a la izquierda y espera la siguiente línea JSON. | `"glucosa":40,"bacterias":0,"estado_glucosa":"bajo","estado_bacterias":"normal","alerta":true,"estado_general":"critico","led_activo":"rojo"`; LED rojo encendido. | `TestFormatoJson.test_umbrales_en_los_bordes`, `TestFirmware.test_cabecera_compilada_da_el_mismo_json_que_python` |
| T02 | Potenciómetros al máximo | Gira los dos del todo a la derecha. | `"glucosa":250,"bacterias":100`, los dos niveles `"alto"`, `"alerta":true`, `"critico"`, LED rojo. En Wokwi (ADC de 12 bits) también 250 y 100. | ídem |
| T03 | Valor justo en el umbral | Gira A0 (GPIO34) despacio mirando la OLED hasta 69, 70, 140 y 141 mg/dL; luego A1 (GPIO35) hasta 39, 40, 69 y 70 %. | Glucosa 69 → `bajo`, 70 y 140 → `normal`, 141 → `alto`. Bacterias 39 → `normal`, 40 → `alto` (LED amarillo si la glucosa es normal), 70 → `critico` (LED rojo). | `TestFormatoJson.test_umbrales_en_los_bordes` |
| T04 | Rebote del botón | Pulsa el botón (D3 / GPIO13) de cinco formas: toque rápido, mantenido 1 s, mantenido 3 s, doble toque muy rápido (< 0,2 s) y doble toque lento. | Una sola línea `[INFO] Boton: sistema APAGADO` o `ENCENDIDO` por pulsación real; el doble toque muy rápido cuenta **una**; soltar no cambia nada. `pulsaciones` sube 1 por pulsación aceptada. | `TestFirmware.test_cabecera_compilada...` (simula rebotes: 2 de 7 flancos cuentan), `test_uno_pines_interrupcion_y_temporizadores` |
| T05 | Equipo apagado | Apaga con el botón y espera la siguiente línea. | `"encendido":false,"estado_general":"apagado","led_activo":"ninguno","alerta":false`; LEDs apagados. Puente: `Equipo APAGADO ... no se publica`. ESP32: `[INFO] Sistema APAGADO: la lectura no se envia a ThingSpeak.` | `TestPuente.test_casos_que_solo_se_guardan_en_el_pc` |
| T06 | RAM del Uno | Abre el Monitor Serie a 9600 justo después de subir el firmware. | `[INFO] RAM libre: N bytes` con N ≥ 400 (455 en el simulador simavr). Sin `[WARN] Menos de 400 bytes libres.` | `TestFirmware.test_uno_pines...` (la RAM se mide después de `oled.begin()`) |
| T07 | JSON corrupto | a) Uno: pulsa RESET justo cuando sale una línea. b) Sin placa: `./iniciar.sh --usb --stdin` y pega `{"glucosa":` y luego una línea válida con `"glucosa":999`. c) `python simulacion/simulador.py --prob-error 0.5`. | `[WARN] Línea descartada: ...` por cada una; el programa **sigue** con la siguiente. En `estado.json`, `lineas_descartadas` sube. El simulador muestra `[WARN] Lectura #N descartada: ...` y al final cuántas descartó. | `TestFormatoJson.test_lineas_malas_dan_value_error`, `TestPuente.test_json_corrupto_y_avisos_no_detienen`, `TestSimulador.test_lineas_danadas_dan_value_error` |
| T08 | USB desconectado | Con el puente en marcha, desenchufa el cable 20 s y vuelve a enchufarlo. | Un aviso `Puerto ... no disponible (...). Reintento cada 5 s...` (no se repite) y, al volver, `Puerto ... abierto`. El puente no se cierra. | — (bucle con `SerialException`; probado a mano) |
| T09 | CSV abierto en Excel | Windows: abre `datos\historial.csv` en Excel, espera 2 lecturas y ciérralo. | **Un** aviso `no se pudo escribir historial.csv (...). ¿Está abierto en Excel? ...`; al cerrar Excel se escriben las filas pendientes y no falta ninguna (cuenta las filas). Las tildes se ven bien. | `TestArchivosLocales.test_historial_cabecera_bloqueo_y_otra_version` |
| T10 | `estado.json` dañado | Para el puente, abre `datos/estado.json`, borra la última `}`, guarda y arráncalo. | `[WARN] estado.json estaba dañado (...); ... y se empieza de cero`. Queda `estado.json.corrupto-<fecha>` y se crea un `estado.json` nuevo con la siguiente lectura. | `TestArchivosLocales.test_json_atomico_y_estado_corrupto` |
| T11 ☁ | Clave incorrecta | a) Cambia una letra de `THINGSPEAK_KEY` en `.env` y arranca el puente. b) Wokwi: cambia una letra en `secrets.h`. Al terminar, deja las claves bien. | a) `[WARN] ThingSpeak respondió '0': NO guardó el dato (...)` o `ThingSpeak HTTP 4xx`; las lecturas **siguen** guardándose en `datos/`. b) `[WARN] ThingSpeak NO guardo el dato (HTTP ..., respuesta "0")`. El canal no suma entradas. | `TestPuente.test_cero_o_codigo_distinto_de_200_es_fallo` |
| T12 | Sin Internet (laptop) | Con el puente en marcha, apaga el Wi-Fi de la laptop 1–2 minutos y vuelve a encenderlo. | `[ERROR] Sin conexión con ThingSpeak (ConnectionError). La lectura queda guardada en el PC.` por cada lectura; `historial.csv` sigue creciendo; al volver Internet, la siguiente lectura se publica. El panel avisa ERROR DE RED. | `TestPuente.test_sin_internet_registra_y_sigue` |
| T13 ☁ | Dos envíos en menos de 15 s | a) `./iniciar.sh --usb --stdin` (con clave) y pega dos líneas válidas de `bloodtek-uno` seguidas. b) Cierra el puente y vuelve a abrirlo antes de 15 s y pega otra. c) Navegador: abre la URL de prueba de la guía 6.1 dos veces seguidas. | a) La primera: `ThingSpeak guardó la entrada #N`; la segunda: `[WARN] Envío omitido: pasaron menos de 15 s ...` (se guarda en el PC). b) También se omite: el puente recuerda el último envío en `estado.json`. c) La segunda respuesta es `0`. | `TestPuente.test_dos_envios_en_menos_de_15_s`, `test_los_15_s_se_respetan_tras_reiniciar_el_puente` |
| T14 ☁ | Wi-Fi caído en Wokwi | Con la simulación en marcha, escribe `w` en el Monitor Serie; espera 2 líneas; escribe `w` otra vez. | `[WARN] Prueba: Wi-Fi cortado a proposito ...`, `[WARN] Wi-Fi caido: ...`; las líneas JSON siguen cada 30 s con `[WARN] Sin Wi-Fi: la lectura no se envia ...`. Con la segunda `w`: `Conectando a Wokwi-GUEST...`, `Wi-Fi conectado` y la siguiente lectura se publica. La simulación nunca se congela. | `TestFirmware.test_esp32_wifi_thingspeak_y_pines_seguros` (sin bucles de espera) |
| T15 ☁ | Publicación normal | Puente con clave (Uno) y Wokwi en marcha 5 minutos. | Canal 1 y canal 2 suman **una entrada cada 30 s**; los widgets Gauge y Lamp cambian al mover los potenciómetros. | `TestPuente.test_publica_los_cinco_campos_y_guarda_siempre`, `test_post_real_con_requests_a_un_servidor_local` |
| T16 | Simulador | `python simulacion/simulador.py --lecturas 30 --semilla 5 --exportar` | Líneas JSON, `[ALERTA]` solo cuando la alerta **se activa**, resumen final y archivos en `datos/simulacion/`. `--lecturas 0` da `[ERROR]` sin traza. | `TestSimulador` (6 pruebas) |
| T17 | Respaldo del panel | Panel abierto con «Ambas fuentes»; para el puente 135 s con Wokwi publicando; vuelve a arrancarlo. | El panel pasa a Wokwi y avisa; al volver el Uno, vuelve a Arduino. | `TestNube.test_failover_arduino_wokwi_arduino` |
| T18 | Pruebas automáticas | `python -m unittest discover -s tests -v` (o `./iniciar.sh --comprobar` / `COMPROBAR.bat`). | `Ran 66 tests ... OK`. Si falta g++, requests o python-dotenv, alguna sale como *skipped*. | — |

## 2. Verificación hecha el 5-dic-2026 (sin placa y sin escribir en los canales reales)

- `tests/test_sistema.py`: **66 pruebas OK** con Python 3.14 (entorno `.venv`) y con Python 3.9.
- Firmware del Uno compilado para `arduino:avr:uno`: 17 914 bytes de flash y 561 bytes de RAM global;
  ejecutado en `simavr`: **455 bytes libres** después de `oled.begin()`.
- Sketch del ESP32 compilado sin avisos con los núcleos 2.0.17 y 4.0 de Espressif.
- `bloodtek_comun.h` compilado con `g++`: el JSON de las 42 622 combinaciones es idéntico al de Python
  y el antirrebote acepta solo las pulsaciones reales.
- Puente: sesión HTTP falsa (200 con número, 200 con «0», 400, sin red) y un servidor HTTP local para
  el POST real con `requests`. **No** se publicó ningún dato de prueba en los canales 1 y 2.
- **Falta (con el hardware y los canales):** T01–T06 en el Uno real y en Wokwi, T08, T09, T11–T15 y
  T17. Anota fecha, resultado y captura de cada una.

## 3. Lista de capturas para el informe

Antes de cada captura, comprueba que **no** se ve ninguna Write API Key (ni la pestaña *API Keys* de
ThingSpeak, ni `.env`, ni `secrets.h`).

| N.º | Captura | Para qué sección |
|---|---|---|
| C01 | Diagrama completo de Wokwi con los rótulos visibles (ESP32, potenciómetros, LEDs con 220 Ω, botón, OLED). | Diseño del circuito (versión B) |
| C02 | Monitor Serie de Wokwi: `Wi-Fi conectado`, 2–3 líneas JSON y `ThingSpeak guardo la entrada #N`. | Funcionamiento ESP32 |
| C03 | Foto del montaje físico del Uno (potenciómetros A0/A1, LEDs D5–D7, botón D3, OLED en A4/A5). | Diseño del circuito (versión A) |
| C04 | Compilación en PlatformIO (`RAM: ... Flash: ...`) y Monitor Serie del Uno con `[INFO] RAM libre: ...` y líneas JSON. | Firmware y memoria (T06) |
| C05 | Terminal del puente con `ThingSpeak guardó la entrada #N` y una línea descartada. | Puente (T07, T15) |
| C06 | Private View del canal 1 con los Gauge de glucosa y bacterias y la Lamp de alerta **encendida**. | ThingSpeak |
| C07 | Private View del canal 2 con los mismos widgets. | ThingSpeak |
| C08 | Pestaña *Sharing* del canal (opción elegida). | ThingSpeak |
| C09 | `historial.csv` exportado abierto en Excel y `estado.json` abierto en VS Code. | Persistencia local |
| C10 | Evidencias de T04 (rebote), T08 (USB), T10 (`estado.json` dañado), T12 (sin Internet), T13 (15 s) y T14 (Wi-Fi caído). | Plan de pruebas |
| C11 | Salida del simulador con `[ALERTA]`, una lectura descartada y el resumen final. | Simulación Python |
| C12 | Panel web: Resumen «En línea» con el Arduino y el aviso de respaldo a Wokwi (T17). | Panel |
| C13 | `Ran 66 tests ... OK`. | Pruebas automáticas |
