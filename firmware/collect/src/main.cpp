// Coleta: ESP32-C3 + LSM6DS3 (I2C) -> porta serial USB -> collector/ no PC.
// O sensor amostra sozinho a 1,66 kHz e guarda na FIFO; aqui só esvaziamos a FIFO em blocos de 16 amostras e
// escrevemos quadros binários na serial (formato em coletor.h). Sem Wi-Fi: a antena fica desligada.
#include <Arduino.h>
#include "coletor.h"
#include "lsm6ds3.h"

void setup() {
  coletor::begin();
  delay(1000);
  while (!imu::begin()) {
    coletor::aviso("LSM6DS3 nao encontrado: confira fios (3V3, GND, SDA, SCL) e CS em 3V3");
    for (int i = 0; i < 200; i++) {   // ~2 s, ainda atendendo o '?' do PC
      coletor::loop();
      delay(10);
    }
  }
  imu::selfCheck();
  coletor::hello();
}

void loop() {
  coletor::loop();

  bool over = false;
  int samples = imu::fifoSamples(&over);
  if (over) {                         // perdeu amostras: limpa a FIFO e pula um seq para o PC registrar o buraco
    imu::fifoReset();
    coletor::skipSeq();
    return;
  }

  uint8_t buf[coletor::COUNT * 6];
  while (samples >= coletor::COUNT) {
    if (!imu::readSamples(buf, coletor::COUNT)) break;   // x,y,z int16 little-endian, já no formato certo
    coletor::enviar(buf);
    samples -= coletor::COUNT;
  }
  delay(2);
}
