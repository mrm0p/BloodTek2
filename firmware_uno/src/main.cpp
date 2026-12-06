/*
  BloodTek: firmware del Arduino Uno FÍSICO (PlatformIO, src/main.cpp).

  ARCHIVO NUEVO (5-dic-2026, cierre del proyecto). Reemplaza a
  arduino/BloodTek_Uno_ThingSpeak/BloodTek_Uno_ThingSpeak.ino (guardado en _archivo/).

  Qué hace:
    - Lee dos potenciómetros que SIMULAN glucosa (A0) y bacterias (A1). Datos educativos, no médicos.
    - Clasifica cada variable en bajo / normal / alto y enciende un LED según el estado general.
    - Muestra los valores en la OLED.
    - Cada 30 s escribe UNA línea JSON por el cable USB. El puente en Python
      (puente/puente_usb_thingspeak.py) la valida, la guarda en el PC y la sube a ThingSpeak.
      El Uno no tiene Wi-Fi: el ESP-01 se descartó.
    - El botón (D2, interrupción INT0) apaga y enciende el monitor.  // NUEVO (6-dic): D2, como está cableado el Uno físico

  Pines (los del circuito armado; NO cambiar):
    A0 potenciómetro de glucosa      A1 potenciómetro de bacterias
    D7 LED rojo   D6 LED amarillo    D5 LED verde (cada uno con su resistencia de 220 ohm)
    D2 botón a GND (INPUT_PULLUP, interrupción INT0)  // NUEVO: antes D3
    OLED SSD1306 I2C 0x3C: SDA = A4, SCL = A5

  Monitor Serie: 9600 baudios. Solo las líneas de datos empiezan con «{»; los avisos empiezan
  con [INFO], [WARN] o [ERROR]. CIERRA el Monitor Serie antes de arrancar el puente: el puerto
  USB solo lo puede abrir un programa a la vez.
*/
#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include "bloodtek_comun.h"   // umbrales, clasificación, antirrebote y línea JSON (iguales en el ESP32)

// ---------------------------------------------------------------- configuración
const uint8_t PIN_GLUCOSA = A0;
const uint8_t PIN_BACTERIAS = A1;
const uint8_t PIN_LED_ROJO = 7;
const uint8_t PIN_LED_AMARILLO = 6;
const uint8_t PIN_LED_VERDE = 5;
const uint8_t PIN_BOTON = 2;           // NUEVO: INT0 en el Uno (el montaje físico tiene el botón en D2)
const uint8_t OLED_DIRECCION = 0x3C;
const unsigned long BAUDIOS = 9600UL;  // la misma velocidad que espera el puente (.env: BLOODTEK_BAUDIOS)
const int RAM_MINIMA = 400;            // objetivo del curso: al menos 400 bytes libres con la OLED iniciada

// ---------------------------------------------------------------- prototipos
// En un .cpp (a diferencia de un .ino) cada función debe declararse antes de usarse.
void alPulsarBoton();
int leerAdcPromedio(uint8_t pin);
void medir();
void actualizarLeds();
void dibujarPantalla();
void revisarBoton(unsigned long ahora);
void enviarLineaJson(unsigned long ahora);
int memoriaLibre();

// ---------------------------------------------------------------- estado global
Adafruit_SSD1306 oled(128, 64, &Wire, -1);  // begin() reserva 1024 bytes de RAM para la imagen
bool oledOk = false;
Lectura lectura = {0, 0, GLUCOSA_MIN, BACTERIAS_MIN, true, 0};
Antirrebote boton;
volatile bool flancoBoton = false;  // la escribe la ISR y la lee loop(): por eso es volatile
bool pantallaPendiente = true;      // redibujar en la próxima vuelta (por ejemplo, tras pulsar el botón)
unsigned long ultimaLectura = 0, ultimaPantalla = 0, ultimoEnvio = 0;

// ---------------------------------------------------------------- setup / loop
void setup() {
  Serial.begin(BAUDIOS);
  pinMode(PIN_LED_ROJO, OUTPUT);
  pinMode(PIN_LED_AMARILLO, OUTPUT);
  pinMode(PIN_LED_VERDE, OUTPUT);
  pinMode(PIN_BOTON, INPUT_PULLUP);  // sin pulsar = HIGH; pulsado = LOW (el botón une D2 con GND)  // NUEVO: D2
  attachInterrupt(digitalPinToInterrupt(PIN_BOTON), alPulsarBoton, FALLING);

  Wire.begin();
  // oled.begin() devuelve true aunque no haya pantalla (solo falla si no hay RAM), así que antes se
  // pregunta por I2C si algo responde en 0x3C. begin() se llama igual: la RAM medida es siempre la peor.
  Wire.beginTransmission(OLED_DIRECCION);
  const bool oledResponde = Wire.endTransmission() == 0;
  const bool hayRamOled = oled.begin(SSD1306_SWITCHCAPVCC, OLED_DIRECCION);
  oledOk = oledResponde && hayRamOled;
  // La RAM se mide DESPUÉS de oled.begin(), que es lo que más memoria pide (1024 bytes).
  const int libre = memoriaLibre();

  Serial.println(F("[INFO] BloodTek Uno: una linea JSON cada 30 s por USB a 9600 baudios."));
  if (!hayRamOled) Serial.println(F("[ERROR] Sin RAM para la imagen de la OLED (1024 bytes)."));
  else if (!oledResponde) Serial.println(F("[ERROR] OLED no responde en 0x3C (revisa SDA=A4, SCL=A5, VCC y GND)."));
  Serial.print(F("[INFO] RAM libre: "));
  Serial.print(libre);
  Serial.println(F(" bytes"));
  if (libre < RAM_MINIMA) Serial.println(F("[WARN] Menos de 400 bytes libres."));
  Serial.println(F("[INFO] Boton D2: pulsa para APAGAR o ENCENDER. Primera linea JSON en 30 s."));  // NUEVO: D2

  medir();
  dibujarPantalla();
  const unsigned long ahora = millis();
  ultimaLectura = ultimaPantalla = ultimoEnvio = ahora;
}

void loop() {
  const unsigned long ahora = millis();
  revisarBoton(ahora);

  // Tres temporizadores independientes: ninguna tarea frena a las otras.
  // Se compara «ahora - ultimo >= intervalo»: así funciona también cuando millis() da la vuelta (49 días).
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
    enviarLineaJson(ahora);
  }
}

// ---------------------------------------------------------------- botón
// Rutina de la interrupción: solo levanta la bandera. Una ISR debe durar microsegundos:
// nada de Serial, delay() ni pantalla aquí dentro. El trabajo lo hace revisarBoton() en loop().
void alPulsarBoton() {
  flancoBoton = true;
}

void revisarBoton(unsigned long ahora) {
  // Se copia y se baja la bandera. Si la ISR la vuelve a subir justo entre las dos líneas, es un
  // rebote de la misma pulsación (microsegundos después), así que no importa perderlo.
  const bool flanco = flancoBoton;
  if (flanco) flancoBoton = false;
  const bool pulsado = digitalRead(PIN_BOTON) == LOW;
  if (!boton.atender(flanco, pulsado, ahora)) return;

  // Lo que el botón ya hacía: alternar APAGADO / ENCENDIDO, apagar los LEDs y reiniciar la cuenta de 30 s.
  lectura.pulsaciones++;
  lectura.encendido = !lectura.encendido;
  Serial.println(lectura.encendido ? F("[INFO] Boton: sistema ENCENDIDO") : F("[INFO] Boton: sistema APAGADO"));
  actualizarLeds();
  pantallaPendiente = true;
  ultimoEnvio = ahora;
}

// ---------------------------------------------------------------- sensores y LEDs
// Promedio de varias lecturas del ADC: el potenciómetro «tiembla» 1 o 2 unidades.
int leerAdcPromedio(uint8_t pin) {
  analogRead(pin);  // la primera lectura tras cambiar de canal puede salir arrastrada: se descarta
  unsigned int suma = 0;
  for (uint8_t i = 0; i < MUESTRAS_ADC; i++) suma += analogRead(pin);  // 8 x 1023 cabe en 16 bits
  return (int)(suma / MUESTRAS_ADC);
}

void medir() {
  lectura.glucosa = glucosaDesdeAdc(leerAdcPromedio(PIN_GLUCOSA));
  lectura.bacterias = bacteriasDesdeAdc(leerAdcPromedio(PIN_BACTERIAS));
  actualizarLeds();
}

void actualizarLeds() {
  const uint8_t led = ledDe(estadoDe(lectura));  // APAGADO -> ningún LED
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
  oled.print(F("BLOODTEK UNO"));
  oled.setCursor(104, 0);
  oled.print(F("USB"));
  oled.drawFastHLine(0, 10, 128, SSD1306_WHITE);

  oled.setCursor(0, 14);
  oled.print(F("GLU "));
  if (lectura.glucosa < 100) oled.print(' ');
  oled.print(lectura.glucosa);
  oled.print(F(" mg/dL"));
  oled.setCursor(92, 14);
  oled.print((const __FlashStringHelper *)pgm_read_ptr(&TXT_NIVEL[nivelGlucosa(lectura.glucosa)]));

  oled.setCursor(0, 26);
  oled.print(F("BAC "));
  if (lectura.bacterias < 100) oled.print(' ');
  if (lectura.bacterias < 10) oled.print(' ');
  oled.print(lectura.bacterias);
  oled.print(F(" %"));
  oled.setCursor(92, 26);
  oled.print((const __FlashStringHelper *)pgm_read_ptr(&TXT_NIVEL[nivelBacterias(lectura.bacterias)]));

  oled.setCursor(0, 38);
  oled.print(F("ESTADO: "));
  oled.print((const __FlashStringHelper *)pgm_read_ptr(&TXT_ESTADO[estadoDe(lectura)]));

  oled.setCursor(0, 52);
  if (!lectura.encendido) oled.print(F("ALERTA: --"));
  else oled.print(hayAlerta(lectura) ? F("ALERTA: SI") : F("ALERTA: NO"));
  oled.setCursor(74, 52);
  oled.print(F("JSON #"));
  oled.print(lectura.seq);
  oled.display();
}

// ---------------------------------------------------------------- línea JSON por USB
void enviarLineaJson(unsigned long ahora) {
  lectura.seq++;
  lectura.t_s = ahora / 1000UL;
  imprimirJson(Serial, F("bloodtek-uno"), lectura);  // campo por campo con Serial.print y F()
  pantallaPendiente = true;                          // la OLED muestra el número de la última línea
}

// ---------------------------------------------------------------- memoria
// Bytes libres entre el final del heap (donde quedó el búfer de la OLED) y la pila.
int memoriaLibre() {
  extern int __heap_start, *__brkval;
  int marca;
  return (int)&marca - (__brkval == 0 ? (int)&__heap_start : (int)__brkval);
}
