#include "lsm6ds3.h"
#include <Wire.h>
#include "configuracao.h"

namespace imu {

constexpr uint8_t REG_WHO_AM_I = 0x0F, REG_CTRL1_XL = 0x10, REG_CTRL3_C = 0x12;
constexpr uint8_t REG_FIFO_CTRL1 = 0x06, REG_FIFO_CTRL2 = 0x07, REG_FIFO_CTRL3 = 0x08;
constexpr uint8_t REG_FIFO_CTRL4 = 0x09, REG_FIFO_CTRL5 = 0x0A;
constexpr uint8_t REG_FIFO_STATUS1 = 0x3A, REG_FIFO_DATA_L = 0x3E;

static uint8_t addr = 0;
static uint32_t usBarramento = 0;     // tempo gasto em transações I2C desde a última leitura de diagnostico()
static int fifoPico = 0;              // maior número de amostras esperando na FIFO (atraso de leitura)

static void writeReg(uint8_t reg, uint8_t v) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  Wire.write(v);
  Wire.endTransmission();
}

static bool readRegs(uint8_t reg, uint8_t *dst, uint8_t n) {
  uint32_t t0 = micros();
  Wire.beginTransmission(addr);
  Wire.write(reg);
  bool ok = Wire.endTransmission(false) == 0 && Wire.requestFrom(addr, n) == n;
  if (ok) for (uint8_t i = 0; i < n; i++) dst[i] = Wire.read();
  usBarramento += micros() - t0;
  return ok;
}

void fifoReset() {
  writeReg(REG_FIFO_CTRL5, 0x00);
  writeReg(REG_FIFO_CTRL5, 0x46);     // contínuo, 1,66 kHz, só acelerômetro
}

int fifoSamples(bool *overrun) {
  uint8_t s[2];
  if (!readRegs(REG_FIFO_STATUS1, s, 2)) return 0;
  *overrun = s[1] & 0x40;
  int n = (s[0] | ((s[1] & 0x0F) << 8)) / 3;  // palavras de 16 bits -> amostras de 3 eixos
  if (n > fifoPico) fifoPico = n;
  return n;
}

void diagnostico(uint32_t *us, int *pico) {
  *us = usBarramento;
  *pico = fifoPico;
  usBarramento = 0;
  fifoPico = 0;
}

bool readSamples(uint8_t *dst, int count) {
  // A FIFO avança sozinha a cada byte lido, então ler em pedaços dá os mesmos dados. Cada pedaço cabe no FIFO de hardware
  // do I2C (32 B), sem depender de interrupção para reabastecê-lo no meio da transação (ver configuracao.h).
  static_assert(LEITURA_AMOSTRAS >= 1 && LEITURA_AMOSTRAS <= 16, "LEITURA_AMOSTRAS: 1 a 16");
  for (int i = 0; i < count; i += LEITURA_AMOSTRAS) {
    int n = count - i < LEITURA_AMOSTRAS ? count - i : LEITURA_AMOSTRAS;
    if (!readRegs(REG_FIFO_DATA_L, dst + i * 6, n * 6)) return false;
  }
  return true;
}

// Defeito medido nas 8 gravações reais (coletas/): uma leitura cortada devolve 0xFFFF do ponto do corte até o FIM do bloco
// (885 de 885 trechos terminam no fim de um bloco de 16 amostras), e a FIFO fica defasada: os eixos passam a vir girados
// (x,y,z -> y,z,x) até o próximo evento. Como o trecho morto sempre inclui a última palavra, ela basta para detectar.
// 0xFFFF = -1 LSB (0,12 mg) é possível num eixo sem gravidade, mas no último eixo (z) de um bloco alinhado é praticamente
// impossível; o pior caso de um alarme falso é descartar 16 amostras boas.
bool blocoValido(const uint8_t *dst, int count) {
  int n = count * 6;
  return !(dst[n - 1] == 0xFF && dst[n - 2] == 0xFF);
}

bool begin() {
  Wire.begin(PIN_SDA, PIN_SCL, I2C_HZ);
  for (uint8_t a : {0x6A, 0x6B}) {    // SA0 em GND = 0x6A, em 3V3 = 0x6B
    addr = a;
    uint8_t id = 0;
    if (!readRegs(REG_WHO_AM_I, &id, 1) || (id != 0x69 && id != 0x6A)) continue;
    Serial.printf("#LSM6DS3 em 0x%02X (WHO_AM_I=0x%02X)\n", a, id);
    writeReg(REG_CTRL3_C, 0x01);      // reset
    delay(20);
    writeReg(REG_CTRL3_C, 0x44);      // BDU + auto-incremento de endereço
    writeReg(REG_CTRL1_XL, 0x88);     // acelerômetro: 1,66 kHz, ±4 g
    writeReg(REG_FIFO_CTRL1, 0x00);
    writeReg(REG_FIFO_CTRL2, 0x00);
    writeReg(REG_FIFO_CTRL3, 0x01);   // só acelerômetro na FIFO, sem decimação
    writeReg(REG_FIFO_CTRL4, 0x00);
    fifoReset();
    return true;
  }
  return false;
}

void selfCheck() {
  constexpr int N = 16;
  uint8_t buf[N * 6];
  delay(100);
  bool over;
  if (fifoSamples(&over) < N || !readSamples(buf, N)) {
    Serial.println("#ERRO autoteste: FIFO sem dados");
    return;
  }
  const int16_t *s = (const int16_t *)buf;
  float sum = 0;
  for (int i = 0; i < N; i++) {
    float x = s[3 * i], y = s[3 * i + 1], z = s[3 * i + 2];
    sum += sqrtf(x * x + y * y + z * z) * LSB_G;
  }
  float m = sum / N;
  Serial.printf("#AUTOTESTE |a| medio = %.2f g (esperado ~1 g)%s\n", m, (m < 0.6f || m > 1.4f) ? "  <-- SUSPEITO" : "");
}

}  // namespace imu
