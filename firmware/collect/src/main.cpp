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

// Contadores desde o boot, impressos a cada STAT_MS em "#STAT": ruins/blocos mede o defeito de leitura da FIFO.
static uint32_t nBlocos = 0, nRuins = 0, nI2c = 0, nOverrun = 0;
constexpr uint32_t STAT_MS = 10000;

// Qualquer anomalia deixa a FIFO defasada (eixos girados dali em diante): limpa a FIFO, que recomeça em x, e pula um seq.
static void recuperar() {
  imu::fifoReset();
  coletor::skipSeq();
}

void loop() {
  coletor::loop();

  static uint32_t tStat = 0;
  if (millis() - tStat >= STAT_MS) {
    uint32_t dt = millis() - tStat;
    tStat = millis();
    uint32_t us;
    int pico;
    imu::diagnostico(&us, &pico);     // pico = atraso máximo da FIFO; barramento = % do tempo gasto em transações I2C
    coletor::estatistica(nBlocos, nRuins, nI2c, nOverrun, pico, (int)(us / 10 / dt));
  }

  bool over = false;
  int samples = imu::fifoSamples(&over);
  if (over) {                         // perdeu amostras: limpa a FIFO e pula um seq para o PC registrar o buraco
    nOverrun++;
    recuperar();
    return;
  }

  uint8_t buf[coletor::COUNT * 6];
  while (samples >= coletor::COUNT) {
    if (!imu::readSamples(buf, coletor::COUNT)) {        // x,y,z int16 little-endian, já no formato certo
      nI2c++;                         // falha no meio da leitura: a FIFO pode ter avançado um pouco, perdendo o alinhamento
      recuperar();
      return;
    }
    if (!imu::blocoValido(buf, coletor::COUNT)) {        // leitura cortada: o bloco e tudo o que vem depois está defasado
      nRuins++;
      recuperar();
      return;
    }
    nBlocos++;
    coletor::enviar(buf);
    samples -= coletor::COUNT;
  }
  delay(2);
}
