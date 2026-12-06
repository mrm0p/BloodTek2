# BloodTek — Guías paso a paso

<!-- NUEVO (5-dic-2026, cierre del proyecto): sustituye a GUIA_ARRANQUE.md (archivado en _archivo/cierre_20261205/). -->

Tres guías, en este orden: **6.1 ThingSpeak** (una sola vez), **6.2 Wokwi** (versión B, ESP32 MicroPython) y
**6.3 Laptop** (versión A, Arduino Uno por USB). Las instrucciones valen para Linux y Windows; donde
cambian, se indican las dos.

| Canal | Lo escribe | Channel ID | Dónde va su Write API Key | Dónde va su Read API Key |
|---|---|---|---|---|
| 1 «BloodTek Arduino» | puente USB (laptop) | 3610496 | `.env` → `THINGSPEAK_KEY=` | `config.local.json` (ya está) |
| 2 «BloodTek WOKWI» | ESP32 MicroPython en Wokwi | 3610920 | `main.py` **solo en Wokwi** → `WRITE_API_KEY` | `config.local.json` (ya está) |

> Las **Write API Keys** nunca van en archivos que se suben a GitHub, en capturas del informe ni en
> un proyecto de Wokwi compartido. `.env` y `config.local.json` están en
> `.gitignore`; en el repositorio `main.py` lleva siempre `PEGA_AQUI_WRITE_KEY_CANAL2`.

---

## 6.1 ThingSpeak

**1. Entra en https://thingspeak.mathworks.com** con tu cuenta y ve a **Channels → My Channels**.
Los dos canales ya existen.

**2. Revisa los campos de cada canal.** Abre el canal → pestaña **Channel Settings**. Deja marcados
solo **Field 1 a Field 5**, con estos nombres (los mismos en los dos canales), y pulsa **Save Channel**
abajo:

| Campo | Nombre sugerido |
|---|---|
| Field 1 | Glucosa (mg/dL) |
| Field 2 | Bacterias (%) |
| Field 3 | Estado glucosa (0 bajo, 1 normal, 2 alto) |
| Field 4 | Estado bacterias (0 bajo, 1 normal, 2 alto) |
| Field 5 | Alerta (0 no, 1 sí) |

Si el canal tenía Field 6 a 8 de una versión anterior, desmárcalos.

**3. Copia las claves.** Pestaña **API Keys** de cada canal:
- **Write API Key**: la del canal 1 va al `.env` de la laptop (guía 6.3, paso 3); la del canal 2, al
  `main.py` de Wokwi (guía 6.2, paso 4).
- **Read API Keys** y **Channel ID**: ya están en `config.local.json`; el panel web los usa para leer.
- Si alguna Write API Key estuvo alguna vez en un archivo compartido (por ejemplo, un sketch viejo
  que se pasó por WhatsApp o se subió a GitHub), pulsa **Generate New Write API Key** y usa la nueva.

**4. Prueba de escritura desde el navegador** (canal 1; para el canal 2 cambia la clave). Pega en la
barra de direcciones, cambiando `TU_WRITE_KEY`:

```text
https://api.thingspeak.com/update?api_key=TU_WRITE_KEY&field1=100&field2=20&field3=1&field4=1&field5=0
```

- Si responde un **número** (1, 2, 3…), ThingSpeak **guardó** el punto: es su número de entrada.
- Si responde **0**, **no** lo guardó: la clave no es la Write de ese canal, o pasaron menos de 15 s
  desde la escritura anterior. Espera 15 s y repite.
- Usa valores **coherentes** (los del ejemplo son «glucosa 100 normal, bacterias 20 normal, sin
  alerta»). El panel descarta un punto con `field1=0` o con códigos que no cuadran con los valores
  (por ejemplo `field1=100&field3=2`), aunque ThingSpeak sí lo guarde.

**5. Prueba de lectura** (cambia `TU_READ_KEY`):

```text
https://api.thingspeak.com/channels/3610496/feeds.json?api_key=TU_READ_KEY&results=2
```

Debe aparecer el punto del paso 4 dentro de `"feeds"`.

**6. Widgets en Private View.** Abre el canal → pestaña **Private View** → botón **Add Widgets**:

| Widget | Nombre | Field | Configuración |
|---|---|---|---|
| **Gauge** | Glucosa | 1 | Min 40, Max 250, Units `mg/dL`. Rangos (Add range): 40–60 rojo, 60–70 amarillo, 70–140 verde, 140–180 amarillo, 180–250 rojo. |
| **Gauge** | Bacterias | 2 | Min 0, Max 100, Units `%`. Rangos: 0–40 verde, 40–70 amarillo, 70–100 rojo. |
| **Lamp Indicator** | Alerta | 5 | Condición «mayor que» (*greater than*) **0**, color rojo: se enciende cuando `field5 = 1`. |
| Numeric Display (opcional) | Estado glucosa / bacterias | 3 / 4 | Muestra el código 0, 1 o 2. |

Haz lo mismo en el canal 2. Las gráficas de Field 1 a 5 ya salen solas en la misma vista.

**7. Compartir.** Pestaña **Sharing** del canal:
- **Keep channel view private**: solo tú. El panel funciona igual, porque lee con la Read API Key.
- **Share channel view only with the following users**: escribe el correo de la cuenta de ThingSpeak
  del profesor o del compañero. **Recomendada para la entrega.**
- **Share channel view with everyone**: cualquiera con el enlace ve la **Public View**. Los widgets de
  Private View no se copian: hay que añadirlos otra vez en Public View.

Compartir la vista **nunca** comparte la Write API Key.

---

## 6.2 Wokwi (versión B: ESP32 MicroPython con Wi-Fi)

<!-- NUEVO (6-dic-2026): la versión oficial es MicroPython (wokwi_micropython/); la C++ se archivó. -->

**1. Abre el proyecto** https://wokwi.com/projects/481988403716087809 con tu sesión iniciada. Si
empiezas de cero: **New Project → MicroPython on ESP32**.

**2. Pega los archivos** de la carpeta `wokwi_micropython/`. En cada pestaña, borra lo que haya y
pega el contenido:
1. `main.py`: el programa (sensores, LEDs, zumbador, OLED y envío a ThingSpeak).
2. `red.py`: la conexión a `Wokwi-GUEST`. Si no existe, créala con **▾ → New file…**.
3. `diagram.json`: el circuito.
   - Potenciómetros: GPIO34 glucosa, GPIO35 bacterias y GPIO32 infección.
   - LEDs: verde 13, amarillo 12 y rojo 14.
   - Zumbador: 27.
   - OLED: SDA 21 y SCL 22.

**3. Comprueba el circuito:** debe verse completo, con los tres potenciómetros, los tres LEDs, el
zumbador y la OLED.

**4. La clave del canal 2:** en `main.py` cambia `WRITE_API_KEY = 'PEGA_AQUI_WRITE_KEY_CANAL2'` por
la **Write API Key del canal 2**. Si dejas el texto de ejemplo, el programa funciona pero no publica:
avisa `[THINGSPEAK] Configura WRITE_API_KEY del canal Wokwi`.

**5. Ejecuta:** pulsa **▶**. En el Monitor Serie debe salir:
1. `[WIFI] Conectado 10.x.x.x`.
2. Un envío nada más arrancar: `[THINGSPEAK] Guardado entry_id=N glucosa=G bacterias=B`.
3. Después, un envío cada 30 s.

Si ThingSpeak no acepta el envío, sale `[THINGSPEAK] Rechazado: 0`. Revisa la clave y espera 60 s.
Deja la pestaña visible: en segundo plano los 30 s se alargan.

**6. Interactúa:** arrastra los potenciómetros. La OLED muestra GLU, BAC, INF y el estado, y
«SIN WIFI» si no hay conexión. La infección solo se muestra: no cambia el estado ni se publica. Solo
se enciende un LED a la vez y el zumbador pita solo en CRÍTICO.

**7. Verifica el canal 2:** abre https://api.thingspeak.com/channels/3610920/feeds.json?results=10.
Cada entrada tiene field1–field5. En el panel web (guía 6.3, paso 9) elige la fuente «Wokwi».

**8. Guarda el proyecto y protege la clave.** Pulsa **Save**.
- Si tu cuenta permite proyectos **privados**, márcalo como privado.
- Si **no** lo permite, cualquiera con el enlace ve `main.py` con la clave dentro. Antes de compartir
  el enlace, vuelve a poner `PEGA_AQUI_WRITE_KEY_CANAL2` y guarda.
- Si ya se compartió con la clave dentro, regenera la Write API Key del canal 2 (guía 6.1, paso 3).

---

## 6.3 Laptop (versión A: Arduino Uno por USB)

**1. Instala lo necesario (una vez):**
- **Python 3.9 o superior** (en Windows marca *Add python.exe to PATH* al instalar).
- **VS Code** con la extensión **PlatformIO IDE** (recomendada). Alternativa: **Arduino IDE 2** con
  las bibliotecas *Adafruit SSD1306* y *Adafruit GFX Library* (Gestor de bibliotecas).

**2. Abre el proyecto** en VS Code: **Archivo → Abrir área de trabajo desde archivo…** →
`BloodTek_ThingSpeak.code-workspace`. Aparecen dos carpetas: «BloodTek» y «Firmware Arduino Uno
(PlatformIO)»; la segunda es la que reconoce PlatformIO.

**3. Crea el `.env`** en la **carpeta raíz del proyecto** (la misma donde están `requirements.txt`,
`iniciar.sh` y `.env.example`; **no** dentro de `puente/`):

- **Linux:**
  ```bash
  cp .env.example .env
  nano .env          # o ábrelo en VS Code
  ```
- **Windows** (elige una forma):
  - **Con VS Code (la más segura):** en el Explorador de VS Code, clic derecho sobre la carpeta
    «BloodTek» → **Nuevo archivo** → escribe `.env` → pega el contenido de `.env.example`.
  - **Con la consola** (cmd abierto en la carpeta del proyecto):
    ```bat
    copy .env.example .env
    notepad .env
    ```
    Como `.env` ya existe, el Bloc de notas lo guarda con ese nombre.
  - **Nunca** con «Nuevo → Documento de texto» del Explorador: queda como `.env.txt` aunque no se vea
    el `.txt`.

  **Comprueba el nombre:** en el Explorador, **Vista → Mostrar → Extensiones de nombre de archivo**
  (Windows 11) o **Vista → Extensiones de nombre de archivo** (Windows 10); o en cmd: `dir /a .env*`.
  Si aparece `.env.txt`, renómbralo a `.env`. (Si te olvidas, el puente lo usa igual y avisa:
  `Encontré «.env.txt»: renómbralo a «.env»`.)

En el `.env` escribe la Write API Key del **canal 1**, sin comillas ni espacios:

```text
THINGSPEAK_KEY=XXXXXXXXXXXXXXXX
```

**4. Instala las dependencias de Python** (pyserial, requests y python-dotenv):

- **Linux:**
  ```bash
  python3 -m venv .venv
  source .venv/bin/activate
  python -m pip install -r requirements.txt
  ```
- **Windows:**
  ```bat
  python -m venv .venv
  .venv\Scripts\activate
  python -m pip install -r requirements.txt
  ```

(`PUENTE_USB.bat` instala las que falten; `iniciar.sh --usb` avisa si falta alguna.)

**5. Conecta el Uno por USB y compila y sube el firmware:**
- **PlatformIO:** en la barra de abajo de VS Code, con el entorno `env:uno`, pulsa **✓ Build** y
  luego **→ Upload**. Desde la terminal: `pio run -d firmware_uno -t upload`.
- **Arduino IDE:** crea una carpeta `BloodTek_Uno`, copia dentro `firmware_uno/src/main.cpp` con el
  nombre `BloodTek_Uno.ino` y `firmware_uno/include/bloodtek_comun.h` tal cual. Abre el `.ino`, elige
  **Arduino Uno** y el puerto, y pulsa **Subir**.
- **Linux:** si sale `Permission denied: /dev/ttyACM0`, ejecuta `sudo usermod -aG dialout $USER` y
  vuelve a iniciar sesión.

**6. (Opcional) Míralo en el Monitor Serie** a **9600** baudios: `[INFO] RAM libre: ...` y una línea
JSON cada 30 s. Gira los potenciómetros y pulsa el botón D2.

**7. Cierra el Monitor Serie** (PlatformIO: papelera de su terminal; Arduino IDE: cierra la pestaña
*Monitor Serie*). Un puerto USB solo lo puede abrir **un** programa a la vez: con el monitor abierto
el puente dirá `Puerto ... no disponible` y reintentará cada 5 s.

**8. Ejecuta el puente** en una terminal (déjala abierta):

```bash
./iniciar.sh --usb                 # Linux
PUENTE_USB.bat                     # Windows (o doble clic)
```

También desde VS Code: **Terminal → Ejecutar tarea… → «BloodTek: 2. Arduino por cable USB»**.
Debe salir `ThingSpeak activado: clave leída del .env`, `Puerto ... abierto` y, a los ~30 s:

```text
[INFO] #1 glucosa=118 (normal) bacterias=22 (normal) alerta=NO LED=verde
[INFO] ThingSpeak guardó la entrada #1 (field1=118 field2=22 field3=1 field4=1 field5=0)
```

Si hay varias placas conectadas, indica el puerto: `./iniciar.sh --usb --puerto /dev/ttyACM0` o
`PUENTE_USB.bat --puerto COM3` (`--listar` muestra los puertos).

**9. Verifica un punto cada 30 s:** en ThingSpeak → canal 1 → **Private View**, el contador
*Entries* sube 1 cada 30 s y los widgets se mueven. Para el panel, en otra terminal: `./iniciar.sh`
(Windows: `INICIAR.bat`) y abre **http://127.0.0.1:8000**.

> La primera vez que arranques el panel con esta versión, la caché vieja
> `database/bloodtek_cache.sqlite3` (de los canales y campos anteriores) se **renombra** como
> `bloodtek_cache_v1_archivada_<fecha>.sqlite3` y se empieza una nueva. No se borra nada; la terminal
> lo avisa con `[BASE] ...`.

**10. Para terminar:** `Ctrl+C` en la terminal del puente (muestra un resumen: lecturas guardadas,
publicadas y descartadas) y en la del panel. Para copiar el historial a un CSV que se pueda abrir en
Excel sin bloquear el original: `python puente/puente_usb_thingspeak.py --exportar`.

### Problemas frecuentes

| Síntoma | Qué hacer |
|---|---|
| `No hay THINGSPEAK_KEY en el .env` | El `.env` no está en la raíz, se llama `.env.txt` o la línea está vacía. |
| `ThingSpeak NO guardó...` (respuesta 0) | La clave es la Read o la del canal 2, o hay otro programa escribiendo en el canal 1. |
| `Sin conexión con ThingSpeak` | No hay Internet. Las lecturas siguen guardándose en `datos/`; se publica la siguiente cuando vuelva. |
| `El Uno tiene el firmware viejo (línea DATA,...)` | Sube `firmware_uno/` (paso 5). |
| `Puerto ... no disponible` | Monitor Serie abierto, cable desconectado o cable que solo carga. El puente reintenta solo. |
| `No encuentro un único Arduino conectado` | No hay placa o hay dos: usa `--puerto`. |
| `historial.csv` abierto en Excel | Un aviso; las filas esperan en memoria y se escriben al cerrar Excel. Mejor usa `--exportar`. |
| El panel muestra SIN DATOS | Ningún canal recibió datos en los últimos 135 s: revisa la terminal del puente o Wokwi. |
