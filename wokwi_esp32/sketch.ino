/*
  BloodTek: simulación en wokwi.com con un ESP32 DevKit v1 que envía DIRECTO a ThingSpeak
  (canal 2 «BloodTek Wokwi») por Wi-Fi.

  ARCHIVO NUEVO (5-dic-2026, cierre del proyecto). Reemplaza a la simulación con Uno + ESP-01
  (en Wokwi el ESP-01 solo se dibuja: no se simula, así que nunca pudo publicar). Aquí el ESP32
  tiene Wi-Fi propio y Wokwi lo conecta a Internet con la red «Wokwi-GUEST».

  Misma lógica que el Uno físico: los rangos, umbrales, clasificación, antirrebote y la línea JSON
  vienen de bloodtek_comun.h (copia idéntica de firmware_uno/include/bloodtek_comun.h).

  Archivos del proyecto en Wokwi (una pestaña cada uno):
    sketch.ino        este archivo
    bloodtek_comun.h  lógica común
    secrets.h         #define THINGSPEAK_WRITE_KEY "..."  (NO se sube al repositorio)
    diagram.json      el circuito
    libraries.txt     Adafruit SSD1306 y Adafruit GFX Library

  Pines (diagram.json):
    GPIO34 potenciómetro de glucosa    GPIO35 potenciómetro de bacterias
      (los dos son del ADC1: el ADC2 deja de funcionar cuando el Wi-Fi está encendido;
       se alimentan con 3V3, no con 5 V, porque el ADC del ESP32 admite como máximo 3,3 V)
    GPIO25 LED rojo   GPIO26 LED amarillo   GPIO27 LED verde (cada uno con 220 ohm)
    GPIO13 botón a GND (INPUT_PULLUP, interrupción por flanco de bajada)
    OLED SSD1306 I2C 0x3C: SDA = GPIO21, SCL = GPIO22, VCC = 3V3

  Monitor Serie: 115200 baudios. Escribe w y pulsa Enter para simular que se cae el Wi-Fi
  (otra vez w para devolverlo): sirve para la prueba «Wi-Fi caído» del plan de pruebas.
*/
#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include "bloodtek_comun.h"

// La Write API Key del canal 2 va en la pestaña secrets.h (ver secrets.example.h).
// Si falta, el programa compila igual, avisa y solo imprime el JSON.
#if __has_include("secrets.h")
#include "secrets.h"
#endif
#ifndef THINGSPEAK_WRITE_KEY
#define THINGSPEAK_WRITE_KEY ""
#warning "Falta secrets.h: el ESP32 no enviara a ThingSpeak (copia secrets.example.h como secrets.h)"
#endif

// ---------------------------------------------------------------- configuración
const uint8_t PIN_GLUCOSA = 34;
const uint8_t PIN_BACTERIAS = 35;
const uint8_t PIN_LED_ROJO = 25;
const uint8_t PIN_LED_AMARILLO = 26;
const uint8_t PIN_LED_VERDE = 27;
const uint8_t PIN_BOTON = 13;
const uint8_t PIN_SDA = 21;
const uint8_t PIN_SCL = 22;
const uint8_t OLED_DIRECCION = 0x3C;
const unsigned long BAUDIOS = 115200UL;

const char *const WIFI_RED = "Wokwi-GUEST";  // red abierta del simulador
const char *const WIFI_CLAVE = "";
const int32_t WIFI_CANAL = 6;                  // Wokwi recomienda el canal 6: conecta unos 4 s antes
const unsigned long WIFI_REINTENTO_MS = 15000UL;

const char *const URL_THINGSPEAK = "http://api.thingspeak.com/update";
const unsigned long MIN_ENTRE_ENVIOS_MS = 15000UL;  // ThingSpeak gratis: 1 escritura cada 15 s por canal
const uint16_t HTTP_TIEMPO_MAX_MS = 5000;           // así un envío lento no frena loop() más de 5 s

// Estado del último envío, para la OLED
const uint8_t TS_NINGUNO = 0, TS_OK = 1, TS_ERROR = 2;

// ---------------------------------------------------------------- estado global
Adafruit_SSD1306 oled(128, 64, &Wire, -1);
bool oledOk = false;
Lectura lectura = {0, 0, GLUCOSA_MIN, BACTERIAS_MIN, true, 0};
Antirrebote boton;
volatile bool flancoBoton = false;
bool pantallaPendiente = true;
unsigned long ultimaLectura = 0, ultimaPantalla = 0, ultimoEnvio = 0;

bool wifiConectado = false;
bool wifiCortadoPrueba = false;  // la prueba «w» del Monitor Serie
unsigned long ultimoIntentoWifi = 0;
bool huboEnvioThingSpeak = false;
unsigned long ultimoEnvioThingSpeak = 0;
uint8_t estadoThingSpeak = TS_NINGUNO;
long ultimaEntrada = 0;

// ---------------------------------------------------------------- prototipos
void ARDUINO_ISR_ATTR alPulsarBoton();
int leerAdcPromedio(uint8_t pin);
void medir();
void actualizarLeds();
void dibujarPantalla();
void revisarBoton(unsigned long ahora);
void revisarMonitorSerie();
void gestionarWifi(unsigned long ahora);
void conectarWifi(unsigned long ahora);
void enviarLectura(unsigned long ahora);
bool enviarThingSpeak(unsigned long ahora);

// ---------------------------------------------------------------- setup / loop
void setup() {
  Serial.begin(BAUDIOS);
  pinMode(PIN_LED_ROJO, OUTPUT);
  pinMode(PIN_LED_AMARILLO, OUTPUT);
  pinMode(PIN_LED_VERDE, OUTPUT);
  pinMode(PIN_BOTON, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_BOTON), alPulsarBoton, FALLING);
  analogReadResolution(12);  // 0-4095; leerAdcPromedio() lo pasa a la escala del Uno (0-1023)

  Wire.begin(PIN_SDA, PIN_SCL);
  Wire.beginTransmission(OLED_DIRECCION);
  const bool oledResponde = Wire.endTransmission() == 0;
  oledOk = oledResponde && oled.begin(SSD1306_SWITCHCAPVCC, OLED_DIRECCION);

  Serial.println();
  Serial.println(F("[INFO] BloodTek Wokwi (ESP32): una linea JSON y un envio a ThingSpeak cada 30 s."));
  if (!oledOk) Serial.println(F("[ERROR] OLED no responde en 0x3C (SDA=GPIO21, SCL=GPIO22)."));
  if (THINGSPEAK_WRITE_KEY[0] == '\0') {
    Serial.println(F("[WARN] Falta THINGSPEAK_WRITE_KEY en secrets.h: solo se imprime el JSON."));
  }
  Serial.println(F("[INFO] Boton GPIO13: APAGAR o ENCENDER. Escribe w para simular la caida del Wi-Fi."));

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  const unsigned long ahora = millis();
  conectarWifi(ahora);  // no espera: el resultado se revisa en loop()

  medir();
  dibujarPantalla();
  ultimaLectura = ultimaPantalla = ultimoEnvio = ahora;
}

void loop() {
  const unsigned long ahora = millis();
  revisarBoton(ahora);
  revisarMonitorSerie();
  gestionarWifi(ahora);

  if (ahora - ultimaLectura >= LECTURA_MS) {
    ultimaLectura = ahora;
    medir();
  }
  if (pantallaPendiente || ahora - ultimaPantalla >= PANTALLA_MS) {
    ultimaPantalla = ahora;
    pantallaPendiente = false;
    dibujarPantalla();
  }
  if (ahora - ultimoEnvio >= ENVIO_MS) {
    ultimoEnvio = ahora;
    enviarLectura(ahora);
  }
}

// ---------------------------------------------------------------- botón
// ARDUINO_ISR_ATTR es la marca que usan los ejemplos oficiales de Espressif para las rutinas de
// interrupción (pone la ISR en la RAM interna cuando el núcleo lo exige).
// Solo levanta la bandera; el trabajo se hace en revisarBoton(), desde loop().
void ARDUINO_ISR_ATTR alPulsarBoton() {
  flancoBoton = true;
}

void revisarBoton(unsigned long ahora) {
  const bool flanco = flancoBoton;
  if (flanco) flancoBoton = false;
  const bool pulsado = digitalRead(PIN_BOTON) == LOW;
  if (!boton.atender(flanco, pulsado, ahora)) return;

  lectura.pulsaciones++;
  lectura.encendido = !lectura.encendido;
  Serial.println(lectura.encendido ? F("[INFO] Boton: sistema ENCENDIDO") : F("[INFO] Boton: sistema APAGADO"));
  actualizarLeds();
  pantallaPendiente = true;
  ultimoEnvio = ahora;  // igual que el Uno: el botón reinicia la cuenta de 30 s
}

// Prueba del plan: «w» corta el Wi-Fi a propósito y otra «w» lo devuelve.
void revisarMonitorSerie() {
  while (Serial.available() > 0) {
    const char c = (char)Serial.read();
    if (c != 'w' && c != 'W') continue;
    wifiCortadoPrueba = !wifiCortadoPrueba;
    if (wifiCortadoPrueba) {
      Serial.println(F("[WARN] Prueba: Wi-Fi cortado a proposito (escribe w para devolverlo)."));
      WiFi.disconnect();
    } else {
      Serial.println(F("[INFO] Prueba: se devuelve el Wi-Fi."));
      conectarWifi(millis());
    }
  }
}

// ---------------------------------------------------------------- Wi-Fi sin bloquear
void conectarWifi(unsigned long ahora) {
  ultimoIntentoWifi = ahora;
  Serial.print(F("[INFO] Conectando a "));
  Serial.print(WIFI_RED);
  Serial.println(F("..."));
  WiFi.begin(WIFI_RED, WIFI_CLAVE, WIFI_CANAL);  // vuelve enseguida: el ESP32 conecta en segundo plano
}

void gestionarWifi(unsigned long ahora) {
  const bool conectado = WiFi.status() == WL_CONNECTED;
  if (conectado != wifiConectado) {  // solo se avisa cuando cambia
    wifiConectado = conectado;
    pantallaPendiente = true;
    if (conectado) {
      Serial.print(F("[INFO] Wi-Fi conectado. IP: "));
      Serial.println(WiFi.localIP());
    } else {
      Serial.println(F("[WARN] Wi-Fi caido: las lecturas siguen por el Monitor Serie y se reintenta solo."));
    }
  }
  // Reconexión automática: si sigue sin conexión, se vuelve a intentar cada 15 s (sin esperar en un bucle).
  if (!conectado && !wifiCortadoPrueba && ahora - ultimoIntentoWifi >= WIFI_REINTENTO_MS) {
    WiFi.disconnect();
    conectarWifi(ahora);
  }
}

// ---------------------------------------------------------------- sensores y LEDs
// El ADC del ESP32 es de 12 bits (0-4095). Dividir entre 4 (>> 2) lo deja en 0-1023, la escala
// del Uno, así los valores y los umbrales son idénticos en las dos versiones.
int leerAdcPromedio(uint8_t pin) {
  uint32_t suma = 0;
  for (uint8_t i = 0; i < MUESTRAS_ADC; i++) suma += analogRead(pin);
  return (int)((suma / MUESTRAS_ADC) >> 2);
}

void medir() {
  lectura.glucosa = glucosaDesdeAdc(leerAdcPromedio(PIN_GLUCOSA));
  lectura.bacterias = bacteriasDesdeAdc(leerAdcPromedio(PIN_BACTERIAS));
  actualizarLeds();
}

void actualizarLeds() {
  const uint8_t led = ledDe(estadoDe(lectura));
  digitalWrite(PIN_LED_VERDE, led == LED_VERDE ? HIGH : LOW);
  digitalWrite(PIN_LED_AMARILLO, led == LED_AMARILLO ? HIGH : LOW);
  digitalWrite(PIN_LED_ROJO, led == LED_ROJO ? HIGH : LOW);
}

// ---------------------------------------------------------------- pantalla
void dibujarPantalla() {
  if (!oledOk) return;
  oled.clearDisplay();
  oled.setTextSize(1);
  oled.setTextColor(SSD1306_WHITE);

  oled.setCursor(0, 0);
  oled.print(F("BLOODTEK WOKWI"));
  oled.setCursor(92, 0);
  oled.print('#');
  oled.print(lectura.seq);
  oled.drawFastHLine(0, 10, 128, SSD1306_WHITE);

  oled.setCursor(0, 14);
  oled.print(F("GLU "));
  if (lectura.glucosa < 100) oled.print(' ');
  oled.print(lectura.glucosa);
  oled.print(F(" mg/dL"));
  oled.setCursor(92, 14);
  oled.print((const __FlashStringHelper *)pgm_read_ptr(&TXT_NIVEL[nivelGlucosa(lectura.glucosa)]));

  oled.setCursor(0, 24);
  oled.print(F("BAC "));
  if (lectura.bacterias < 100) oled.print(' ');
  if (lectura.bacterias < 10) oled.print(' ');
  oled.print(lectura.bacterias);
  oled.print(F(" %"));
  oled.setCursor(92, 24);
  oled.print((const __FlashStringHelper *)pgm_read_ptr(&TXT_NIVEL[nivelBacterias(lectura.bacterias)]));

  oled.setCursor(0, 34);
  oled.print(F("ESTADO: "));
  oled.print((const __FlashStringHelper *)pgm_read_ptr(&TXT_ESTADO[estadoDe(lectura)]));

  oled.setCursor(0, 44);
  if (!lectura.encendido) oled.print(F("ALERTA: --"));
  else oled.print(hayAlerta(lectura) ? F("ALERTA: SI") : F("ALERTA: NO"));

  oled.setCursor(0, 56);
  oled.print(wifiConectado ? F("WiFi OK") : F("WiFi --"));
  oled.setCursor(54, 56);
  if (estadoThingSpeak == TS_OK) {
    oled.print(F("TS OK #"));
    oled.print(ultimaEntrada);
  } else if (estadoThingSpeak == TS_ERROR) {
    oled.print(F("TS ERROR"));
  } else {
    oled.print(F("TS --"));
  }
  oled.display();
}

// ---------------------------------------------------------------- JSON y ThingSpeak
void enviarLectura(unsigned long ahora) {
  lectura.seq++;
  lectura.t_s = ahora / 1000UL;
  imprimirJson(Serial, F("bloodtek-wokwi"), lectura);  // la misma línea que el Uno, con otro dispositivo
  enviarThingSpeak(ahora);
  pantallaPendiente = true;
}

// Devuelve true solo si ThingSpeak GUARDÓ la lectura: HTTP 200 y una respuesta distinta de "0".
// ThingSpeak contesta 200 incluso cuando rechaza el dato (clave mala o menos de 15 s): entonces el
// cuerpo es "0". Si lo guarda, el cuerpo es el número de la entrada (1, 2, 3...).
// Deja en estadoThingSpeak lo que mostrará la OLED: OK, ERROR o «--» si no tocaba enviar.
bool enviarThingSpeak(unsigned long ahora) {
  if (!lectura.encendido) {
    Serial.println(F("[INFO] Sistema APAGADO: la lectura no se envia a ThingSpeak."));
    estadoThingSpeak = TS_NINGUNO;
    return false;
  }
  if (THINGSPEAK_WRITE_KEY[0] == '\0') {
    Serial.println(F("[WARN] Sin Write API Key (secrets.h): la lectura no se envia."));
    estadoThingSpeak = TS_NINGUNO;
    return false;
  }
  estadoThingSpeak = TS_ERROR;  // pasa a OK solo si ThingSpeak confirma el guardado
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println(F("[WARN] Sin Wi-Fi: la lectura no se envia (se intenta con la siguiente)."));
    return false;
  }
  if (huboEnvioThingSpeak && ahora - ultimoEnvioThingSpeak < MIN_ENTRE_ENVIOS_MS) {
    Serial.println(F("[WARN] Menos de 15 s desde el ultimo envio: se omite (limite de ThingSpeak)."));
    return false;
  }

  char cuerpo[128];  // ~80 caracteres: api_key + 5 campos
  snprintf(cuerpo, sizeof(cuerpo), "api_key=%s&field1=%d&field2=%d&field3=%u&field4=%u&field5=%d",
           THINGSPEAK_WRITE_KEY, lectura.glucosa, lectura.bacterias,
           (unsigned)nivelGlucosa(lectura.glucosa), (unsigned)nivelBacterias(lectura.bacterias),
           hayAlerta(lectura) ? 1 : 0);

  WiFiClient cliente;
  HTTPClient http;
  http.setConnectTimeout(HTTP_TIEMPO_MAX_MS);
  http.setTimeout(HTTP_TIEMPO_MAX_MS);
  if (!http.begin(cliente, URL_THINGSPEAK)) {
    Serial.println(F("[ERROR] No se pudo preparar la peticion HTTP."));
    return false;
  }
  http.addHeader("Content-Type", "application/x-www-form-urlencoded");
  huboEnvioThingSpeak = true;
  ultimoEnvioThingSpeak = ahora;  // cuenta como escritura aunque falle: así nunca se insiste antes de 15 s
  const int codigo = http.POST((uint8_t *)cuerpo, strlen(cuerpo));
  // En el ESP32 sobra RAM, así que la respuesta se lee como String (en el Uno no se usa String).
  String respuesta = codigo > 0 ? http.getString() : String();
  http.end();
  respuesta.trim();

  if (codigo <= 0) {
    Serial.print(F("[ERROR] ThingSpeak no contesto: "));
    Serial.println(http.errorToString(codigo));
    return false;
  }
  const long entrada = respuesta.toInt();  // "0" o un texto que no es número -> 0
  if (codigo != 200 || entrada <= 0) {
    Serial.print(F("[WARN] ThingSpeak NO guardo el dato (HTTP "));
    Serial.print(codigo);
    Serial.print(F(", respuesta \""));
    Serial.print(respuesta);
    Serial.println(F("\"): revisa la Write API Key o espera 15 s entre envios."));
    return false;
  }
  ultimaEntrada = entrada;
  estadoThingSpeak = TS_OK;
  Serial.print(F("[INFO] ThingSpeak guardo la entrada #"));
  Serial.println(entrada);
  return true;
}
