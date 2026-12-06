# BloodTek: lo que falta para terminar de configurar

<!-- NUEVO (6-dic-2026): lista de pasos pendientes, en orden. -->

Ya está hecho: el código, las 67 pruebas automáticas, los dos canales de ThingSpeak (con sus 5 campos
y públicos), `config.local.json` y la Write API Key del canal 1 en `.env`. Lo que queda es esto, en
este orden. Marca cada casilla al terminarla.

| Canal | ID | Lo escribe | Write API Key |
|---|---|---|---|
| 1 «BloodTek Arduino» | 3610496 | Arduino Uno → puente USB en la laptop | `.env` (ya está) |
| 2 «BloodTek WOKWI» | 3610920 | ESP32 MicroPython en Wokwi | dentro de `main.py` **solo en Wokwi** |

---

## Paso 1. ThingSpeak (5 min)

- [ ] **1.1 Corrige el nombre del canal 1.** En ThingSpeak se llama «Bloodtek Arduino» (t minúscula; comprobado el 06/12). Entra en
  **Channels → My Channels → Bloodtek Arduino → Channel Settings**, cambia **Name** a
  `BloodTek Arduino` y pulsa **Save Channel**. Cambia solo **Name**: el ID, los campos y las claves no cambian, y no hay que tocar ningún archivo.  <!-- NUEVO (6-dic-2026): nombre actual -->
  Comprobación: https://api.thingspeak.com/channels/3610496/feeds.json?results=0 debe mostrar `"name":"BloodTek Arduino"`.
- [ ] **1.2 Copia la Write API Key del canal 2:** abre **BloodTek WOKWI → API Keys** y copia la
  **Write API Key**. Se usa en el paso 2.4. No la pegues en ningún archivo del proyecto.

## Paso 2. Wokwi: canal 2 (10 min)

- [ ] **2.1** Abre tu proyecto https://wokwi.com/projects/481988403716087809 con tu sesión iniciada.
- [ ] **2.2 Sustituye los tres archivos** por los de la carpeta `wokwi_micropython/`. En cada
  pestaña, selecciona todo (Ctrl+A), bórralo y pega el contenido nuevo:
  - `main.py`
  - `red.py`. Si no existe esa pestaña, créala con la flecha **▾** → **New file…** → `red.py`.
  - `diagram.json`
- [ ] **2.3** Comprueba que el circuito tiene estos componentes:
  - tres potenciómetros: GPIO34 glucosa, GPIO35 bacterias y GPIO32 infección;
  - LED verde en 13, amarillo en 12 y rojo en 14;
  - zumbador en 27;
  - OLED en 21 (SDA) y 22 (SCL).
- [ ] **2.4 Pon la clave:** en la pestaña `main.py` cambia
  `WRITE_API_KEY = 'PEGA_AQUI_WRITE_KEY_CANAL2'` por tu Write API Key del canal 2, entre comillas.
- [ ] **2.5** Pulsa **▶**. En el Monitor Serie debe salir:
  ```
  [BLOODTEK-WOKWI] ESP32 -> ThingSpeak canal 2, un envio cada 30 s
  [WIFI] Intento 1 de conexion a Wokwi-GUEST
  [WIFI] Conectado 10.x.x.x
  [THINGSPEAK] Guardado entry_id=1 glucosa=145 bacterias=0
  ```
  Después debe aparecer una línea `Guardado` nueva cada 30 s. Deja la pestaña de Wokwi visible: en
  segundo plano la simulación va más lenta.
- [ ] **2.6 Verifica el canal 2:** abre
  https://api.thingspeak.com/channels/3610920/feeds.json?results=10
  Cada entrada debe tener field1–field5 y ninguna infección.
- [ ] **2.7 Casos límite.** Gira los potenciómetros con el ratón y comprueba:

  | Glucosa | Bacterias | LED | Zumbador | field3 | field4 | field5 |
  |---|---|---|---|---|---|---|
  | 100 | 10 % | verde | no | 1 | 1 | 0 |
  | 100 | 40 % | amarillo | no | 1 | 2 | 1 |
  | 40 (al mínimo) | cualquiera | rojo | sí | 0 | — | 1 |
- [ ] **2.8 Guarda y protege la clave.** Pulsa **Save**.
  - Si tu cuenta permite proyectos privados, márcalo como privado.
  - Si no lo permite, cualquiera con el enlace ve tu clave. Antes de compartir el enlace (con el
    profesor o en el informe), vuelve a poner `PEGA_AQUI_WRITE_KEY_CANAL2` y guarda.
  - Si ya se compartió con la clave dentro: ThingSpeak → canal 2 → **API Keys → Generate New Write
    API Key**, y pega la nueva solo en Wokwi.

## Paso 3. Arduino Uno: canal 1 (20 min)

- [ ] **3.1 No hay que tocar ningún cable.** El firmware ya usa los pines de tu montaje: botón en
  D2 (interrupción INT0), potenciómetros en A0/A1, LEDs en D5/D6/D7 y OLED en A4/A5. Si el ESP-01 sigue
  conectado en D10/D11, puede quedarse: el firmware no lo usa.  <!-- NUEVO (6-dic): botón en D2 por software -->
- [ ] **3.2 Sube el firmware** con PlatformIO. En VS Code, abre la carpeta del workspace
  «Firmware Arduino Uno (PlatformIO)» y pulsa **→ Upload** en la barra inferior. Con el Arduino IDE:
  guía 6.3, paso 5.
- [ ] **3.3** Abre el Monitor Serie a 9600 baudios. Cada 30 s debe salir una línea que empieza por
  `{"dispositivo":"bloodtek-uno",...`. **Cierra el monitor** antes del paso siguiente: el puerto solo
  lo puede usar un programa a la vez.
- [ ] **3.4 Arranca el puente:** `./iniciar.sh --usb` en Linux o `PUENTE_USB.bat` en Windows. Cada
  30 s debe decir que ThingSpeak guardó la entrada.
  - En Linux, si el puerto da «Permission denied»: `sudo usermod -aG dialout $USER`, cierra la
    sesión y vuelve a entrar.
- [ ] **3.5 Verifica el canal 1:** https://api.thingspeak.com/channels/3610496/feeds.json?results=10
- [ ] **3.6** Pulsa el botón. El equipo se apaga y deja de publicar; las líneas se siguen guardando
  en `datos/historial.csv`. Vuelve a pulsar para encenderlo.

## Paso 4. Panel web (5 min)

- [ ] **4.1** En otra terminal: `./iniciar.sh` (Linux) o `INICIAR.bat` (Windows). Abre
  http://127.0.0.1:8000
- [ ] **4.2** La primera vez, la caché vieja se renombra a
  `database/bloodtek_cache_v1_archivada_<fecha>.sqlite3` y empieza una nueva. No se borra nada.
- [ ] **4.3** Comprueba:
  - Arduino y Wokwi aparecen «En línea».
  - La Comparativa muestra dos líneas.
  - Si los canales tenían entradas de otro formato, en Eventos aparece **un solo** AVISO
    «Entradas con formato anterior ignoradas (N)».
- [ ] **4.4 Respaldo:** desconecta el USB del Uno. A los 135 s el panel debe pasar al canal Wokwi y
  avisarlo.

## Paso 5. Compañero en Windows (15 min)

- [ ] **5.1** Invítalo al repositorio: GitHub → **Settings → Collaborators**. Él lo clona con
  `git clone <url>`.
- [ ] **5.2** Él crea sus dos archivos privados, que **no** vienen en el repositorio:
  - `.env`: copia `.env.example` y rellena `THINGSPEAK_KEY=` con la Write API Key del canal 1. Pásale
    la clave por un canal privado, nunca por un chat de grupo. Comprueba con `dir /a .env*` que no
    se llama `.env.txt`.
  - `config.local.json`: copia `config.example.json` y pon los IDs 3610496 y 3610920. Los canales
    son públicos, así que la `read_api_key` puede quedar vacía.
- [ ] **5.3** Él instala las dependencias (`python -m venv .venv` y
  `.venv\Scripts\pip install -r requirements.txt`) y ejecuta `COMPROBAR.bat`. Deben pasar las 67
  pruebas.

## Paso 6. GitHub (5 min)

- [ ] **6.1** `git status`: **no** debe aparecer `.env`, `config.local.json`, `_archivo/`, `datos/`
  ni ningún `respaldo_*.zip`.
- [ ] **6.2** `./iniciar.sh --comprobar`: la prueba de claves falla si alguna Write API Key quedó en
  un archivo que se va a subir.
- [ ] **6.3** `git add -A` y `git commit -m "Wokwi MicroPython oficial; panel: avisos de formato y HTTP"`.
  La carpeta `wokwi_esp32/` aparece como borrada porque se archivó, y eso es correcto.
- [ ] **6.4** `git push`. Si todavía no hay repositorio remoto, créalo **privado**:
  `gh repo create BloodTek --private --source=. --push`.

## Paso 7. Pruebas finales y capturas para el informe

- [ ] **7.1** Haz las pruebas con hardware T01–T17 de [PLAN_DE_PRUEBAS.md](PLAN_DE_PRUEBAS.md).
- [ ] **7.2** Saca las capturas C01–C13 de la misma lista. Antes de cada una, comprueba que no se ve
  ninguna Write API Key: ni la pestaña `main.py` de Wokwi ni la página **API Keys** de ThingSpeak.
- [ ] **7.3** Si alguna vez compartiste los sketches viejos o los `respaldo_*.zip` (contienen
  claves): regenera las Write API Keys de los dos canales. Luego actualiza `.env` y Wokwi.

---

**Si algo falla**, consulta la tabla de problemas frecuentes al final de
[GUIAS_PASO_A_PASO.md](GUIAS_PASO_A_PASO.md).
