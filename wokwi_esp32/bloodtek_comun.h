/*
  bloodtek_comun.h: lógica común de los dos dispositivos de BloodTek.

  ARCHIVO NUEVO (5-dic-2026, cierre del proyecto). Lo usan, SIN CAMBIOS, los dos firmwares:
    - firmware_uno/src/main.cpp  (Arduino Uno físico, envía por USB al puente)
    - wokwi_esp32/sketch.ino     (ESP32 simulado en wokwi.com, envía directo a ThingSpeak)

  ¿Por qué un archivo común? Así los rangos, los umbrales, la clasificación bajo/normal/alto,
  el antirrebote y la línea JSON son EXACTAMENTE los mismos en las dos versiones: no hay dos
  copias que puedan quedar distintas. Los mismos números están en puente/bloodtek_datos.py
  (puente y simulador) y la prueba automática tests/test_sistema.py comprueba que coinciden.

  Este archivo existe dos veces en el repositorio porque Wokwi necesita cada archivo dentro del
  proyecto: firmware_uno/include/bloodtek_comun.h es el ORIGINAL y wokwi_esp32/bloodtek_comun.h
  es una copia idéntica. Si cambias uno, copia el otro: la prueba automática avisa si difieren.

  Solo usa lo que existe en los dos núcleos (AVR y ESP32): Print, F() y PROGMEM.
  En el ESP32 PROGMEM no hace nada (la flash ya se lee directamente), pero compila igual.
*/
#ifndef BLOODTEK_COMUN_H
#define BLOODTEK_COMUN_H

#include <Arduino.h>

// ---------------------------------------------------------------- escala y rangos
// Los dos firmwares entregan el potenciómetro en la escala del ADC del Uno (10 bits, 0-1023).
// El ESP32 tiene un ADC de 12 bits (0-4095) y divide entre 4 antes de llamar a estas funciones.
const int ADC_MAX_UNO = 1023;

const int GLUCOSA_MIN = 40;    // mg/dL con el potenciómetro al mínimo
const int GLUCOSA_MAX = 250;   // mg/dL con el potenciómetro al máximo
const int BACTERIAS_MIN = 0;   // %
const int BACTERIAS_MAX = 100; // %

// ---------------------------------------------------------------- umbrales de clasificación
// Los MISMOS en el Uno, el ESP32, el puente y el simulador (puente/bloodtek_datos.py).
const int GLU_MIN_NORMAL = 70;   // glucosa < 70 mg/dL      -> "bajo"
const int GLU_MAX_NORMAL = 140;  // glucosa > 140 mg/dL     -> "alto"  (70 y 140 todavía son "normal")
const int BAC_ALTO = 40;         // bacterias >= 40 %       -> "alto"  (las bacterias nunca son "bajo")
// Límites del estado general, que decide qué LED se enciende: fuera de ellos el estado es CRÍTICO.
const int GLU_MIN_ALERTA = 60;
const int GLU_MAX_ALERTA = 180;
const int BAC_CRITICO = 70;

// ---------------------------------------------------------------- tiempos (millis)
// Cada tarea tiene su propio temporizador: ninguna espera a otra con delay().
const unsigned long LECTURA_MS = 250UL;     // leer los potenciómetros y actualizar los LEDs
const unsigned long PANTALLA_MS = 1000UL;   // redibujar la OLED (tarda ~25 ms: no conviene hacerlo siempre)
const unsigned long ENVIO_MS = 30000UL;     // una línea JSON cada 30 s (y en el ESP32, un envío a ThingSpeak)
const unsigned long ANTIRREBOTE_MS = 200UL; // el botón debe estar 200 ms suelto antes de aceptar otra pulsación
const uint8_t MUESTRAS_ADC = 8;             // lecturas promediadas por potenciómetro (quita el «temblor»)

// ---------------------------------------------------------------- códigos
// Nivel de cada variable. El número es también el código de field3 y field4 en ThingSpeak.
const uint8_t NIVEL_BAJO = 0;
const uint8_t NIVEL_NORMAL = 1;
const uint8_t NIVEL_ALTO = 2;
// Estado general del equipo (decide el LED).
const uint8_t ESTADO_NORMAL = 0;   // LED verde
const uint8_t ESTADO_ALERTA = 1;   // LED amarillo
const uint8_t ESTADO_CRITICO = 2;  // LED rojo
const uint8_t ESTADO_APAGADO = 3;  // botón en APAGADO: ningún LED
// LED encendido. LED = estado + 1, salvo APAGADO (0 = ninguno).
const uint8_t LED_NINGUNO = 0;
const uint8_t LED_VERDE = 1;
const uint8_t LED_AMARILLO = 2;
const uint8_t LED_ROJO = 3;

// ---------------------------------------------------------------- textos del JSON (en la flash)
// En el Uno la RAM es de 2 KB: los textos van en la flash (PROGMEM) y se leen con pgm_read_ptr().
const char TXT_BAJO[] PROGMEM = "bajo";
const char TXT_NORMAL[] PROGMEM = "normal";
const char TXT_ALTO[] PROGMEM = "alto";
const char TXT_ALERTA[] PROGMEM = "alerta";
const char TXT_CRITICO[] PROGMEM = "critico";
const char TXT_APAGADO[] PROGMEM = "apagado";
const char TXT_NINGUNO[] PROGMEM = "ninguno";
const char TXT_VERDE[] PROGMEM = "verde";
const char TXT_AMARILLO[] PROGMEM = "amarillo";
const char TXT_ROJO[] PROGMEM = "rojo";
const char *const TXT_NIVEL[] PROGMEM = {TXT_BAJO, TXT_NORMAL, TXT_ALTO};                     // índice = NIVEL_*
const char *const TXT_ESTADO[] PROGMEM = {TXT_NORMAL, TXT_ALERTA, TXT_CRITICO, TXT_APAGADO};  // índice = ESTADO_*
const char *const TXT_LED[] PROGMEM = {TXT_NINGUNO, TXT_VERDE, TXT_AMARILLO, TXT_ROJO};      // índice = LED_*

// ---------------------------------------------------------------- una lectura
struct Lectura {
  unsigned long seq;         // número de línea JSON desde el arranque: 1, 2, 3...
  unsigned long t_s;         // segundos desde el arranque (el Arduino no tiene reloj)
  int glucosa;               // mg/dL (40-250)
  int bacterias;             // % (0-100)
  bool encendido;            // false después de pulsar el botón (APAGADO)
  unsigned int pulsaciones;  // pulsaciones aceptadas del botón desde el arranque
};

// ---------------------------------------------------------------- conversión y clasificación
// Lo mismo que map(adc, 0, 1023, minimo, maximo), escrito a mano para que se vea que es igual en
// los dos núcleos y en Python (mapear() del simulador). Se usa long: 1023 x 210 no cabe en un int del Uno.
inline int escalarAdc(int adc10, int minimo, int maximo) {
  if (adc10 < 0) adc10 = 0;
  if (adc10 > ADC_MAX_UNO) adc10 = ADC_MAX_UNO;
  return (int)((long)adc10 * (maximo - minimo) / ADC_MAX_UNO + minimo);
}
inline int glucosaDesdeAdc(int adc10) { return escalarAdc(adc10, GLUCOSA_MIN, GLUCOSA_MAX); }
inline int bacteriasDesdeAdc(int adc10) { return escalarAdc(adc10, BACTERIAS_MIN, BACTERIAS_MAX); }

inline uint8_t nivelGlucosa(int glucosa) {
  if (glucosa < GLU_MIN_NORMAL) return NIVEL_BAJO;
  return glucosa > GLU_MAX_NORMAL ? NIVEL_ALTO : NIVEL_NORMAL;
}
inline uint8_t nivelBacterias(int bacterias) {
  return bacterias >= BAC_ALTO ? NIVEL_ALTO : NIVEL_NORMAL;
}
// Estado general con el equipo encendido (la misma regla que tenía medir() en el sketch anterior).
inline uint8_t estadoGeneral(int glucosa, int bacterias) {
  if (GLU_MIN_NORMAL <= glucosa && glucosa <= GLU_MAX_NORMAL && bacterias < BAC_ALTO) return ESTADO_NORMAL;
  if (GLU_MIN_ALERTA <= glucosa && glucosa <= GLU_MAX_ALERTA && bacterias < BAC_CRITICO) return ESTADO_ALERTA;
  return ESTADO_CRITICO;
}
inline uint8_t estadoDe(const Lectura &l) {
  return l.encendido ? estadoGeneral(l.glucosa, l.bacterias) : ESTADO_APAGADO;
}
inline uint8_t ledDe(uint8_t estado) {
  return estado == ESTADO_APAGADO ? LED_NINGUNO : (uint8_t)(estado + 1);
}
// Alerta = equipo encendido y alguna variable fuera de lo normal (es lo mismo que estado != NORMAL).
// Con el equipo APAGADO no hay alerta: los LEDs están apagados y nadie vigila.
inline bool hayAlerta(const Lectura &l) {
  return l.encendido && (nivelGlucosa(l.glucosa) != NIVEL_NORMAL || nivelBacterias(l.bacterias) != NIVEL_NORMAL);
}

// ---------------------------------------------------------------- antirrebote del botón
// La interrupción (ISR) solo pone una bandera; esto se llama desde loop() con esa bandera.
// Después de aceptar una pulsación se ignoran TODOS los flancos hasta que el botón lleve 200 ms
// seguidos suelto: así no cuentan ni los rebotes al pulsar ni los rebotes al soltar.
// Una pulsación no se pierde aunque loop() estuviera ocupado (por ejemplo, el ESP32 enviando a
// ThingSpeak): la bandera la guarda hasta que loop() la atiende.
struct Antirrebote {
  bool esperandoSoltar = true;   // al arrancar también: un botón pulsado durante el reinicio no cuenta
  unsigned long marca = 0;       // última vez que se vio el botón pulsado o rebotando

  // flanco: la ISR vio un flanco de bajada. pulsado: el pin está ahora en LOW.
  // Devuelve true una sola vez por pulsación.
  bool atender(bool flanco, bool pulsado, unsigned long ahora) {
    if (esperandoSoltar) {
      if (flanco || pulsado) marca = ahora;                      // sigue pulsado o rebota
      else if (ahora - marca >= ANTIRREBOTE_MS) esperandoSoltar = false;  // suelto y estable: listo
      return false;
    }
    if (!flanco) return false;
    esperandoSoltar = true;   // pulsación aceptada: desde ahora se ignoran los rebotes
    marca = ahora;
    return true;
  }
};

// ---------------------------------------------------------------- línea JSON
// Escribe la lectura como UN objeto JSON en UNA línea terminada en \r\n, campo por campo con
// print() y F(): sin String ni ArduinoJson, así no se gasta RAM en armar el texto.
// Ejemplo (en una sola línea):
// {"dispositivo":"bloodtek-uno","seq":12,"t_s":360,"glucosa":213,"bacterias":16,"estado_glucosa":"alto",
//  "estado_bacterias":"normal","alerta":true,"estado_general":"critico","led_activo":"rojo",
//  "encendido":true,"pulsaciones":0}
inline void imprimirTextoFlash(Print &salida, const char *const tabla[], uint8_t indice) {
  salida.print('"');
  salida.print((const __FlashStringHelper *)pgm_read_ptr(&tabla[indice]));
  salida.print('"');
}

inline void imprimirJson(Print &salida, const __FlashStringHelper *dispositivo, const Lectura &l) {
  const uint8_t estado = estadoDe(l);
  salida.print(F("{\"dispositivo\":\""));    salida.print(dispositivo);
  salida.print(F("\",\"seq\":"));            salida.print(l.seq);
  salida.print(F(",\"t_s\":"));              salida.print(l.t_s);
  salida.print(F(",\"glucosa\":"));          salida.print(l.glucosa);
  salida.print(F(",\"bacterias\":"));        salida.print(l.bacterias);
  salida.print(F(",\"estado_glucosa\":"));   imprimirTextoFlash(salida, TXT_NIVEL, nivelGlucosa(l.glucosa));
  salida.print(F(",\"estado_bacterias\":")); imprimirTextoFlash(salida, TXT_NIVEL, nivelBacterias(l.bacterias));
  salida.print(F(",\"alerta\":"));           salida.print(hayAlerta(l) ? F("true") : F("false"));
  salida.print(F(",\"estado_general\":"));   imprimirTextoFlash(salida, TXT_ESTADO, estado);
  salida.print(F(",\"led_activo\":"));       imprimirTextoFlash(salida, TXT_LED, ledDe(estado));
  salida.print(F(",\"encendido\":"));        salida.print(l.encendido ? F("true") : F("false"));
  salida.print(F(",\"pulsaciones\":"));      salida.print(l.pulsaciones);
  salida.print(F("}\r\n"));
}

#endif  // BLOODTEK_COMUN_H
