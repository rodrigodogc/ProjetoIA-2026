#include "coletor.h"
#include "configuracao.h"
#include "lsm6ds3.h"

namespace coletor {

constexpr int HDR = 6;                // A5 5A | seq u16 | count u8 | crc8
constexpr int BLOCOS = 4;             // BLOCOS × COUNT amostras por quadro (64 = ~26 quadros/s)
constexpr int AMOSTRAS = BLOCOS * COUNT;
constexpr int PKT = HDR + AMOSTRAS * 6;
static uint8_t pkt[PKT];
static int blocos = 0;                // blocos de COUNT amostras já copiados para pkt
static uint16_t seq = 0;

static uint8_t crc8(const uint8_t *p, size_t n, uint8_t crc = 0) {
  while (n--) {
    crc ^= *p++;
    for (int i = 0; i < 8; i++) crc = (crc & 0x80) ? (crc << 1) ^ 0x07 : crc << 1;
  }
  return crc;
}

void begin() {
  Serial.setTxBufferSize(4096);       // cabe ~5 quadros: segura o sensor enquanto o PC não lê
  Serial.begin(SERIAL_BAUD);
  Serial.setTxTimeoutMs(0);           // sem PC lendo, descarta em vez de travar o laço (que esvazia a FIFO do sensor)
  pkt[0] = 0xA5;
  pkt[1] = 0x5A;
  pkt[4] = AMOSTRAS;
}

void hello() {
  Serial.printf("#HELLO {\"type\":\"hello\",\"device\":\"esp32c3-lsm6ds3\",\"fw\":\"0.4\",\"fs\":%.0f,\"lsb_g\":%.6f,\"range_g\":%.0f}\n",
                FS_HZ, LSB_G, RANGE_G);
}

void estatistica(uint32_t blocos, uint32_t ruins, uint32_t i2c, uint32_t overrun, int fifoPico, int barramentoPct) {
  Serial.printf("#STAT blocos=%lu ruins=%lu i2c=%lu overrun=%lu fifopico=%d barramento=%d%%\n", (unsigned long)blocos,
                (unsigned long)ruins, (unsigned long)i2c, (unsigned long)overrun, fifoPico, barramentoPct);
}

void aviso(const char *texto) {
  Serial.printf("#ERRO %s\n", texto);
}

void loop() {
  bool pedido = false;
  while (Serial.available()) {
    if (Serial.read() == '?') pedido = true;
  }
  if (pedido) hello();
}

void enviar(const uint8_t *samples) {
  memcpy(pkt + HDR + blocos * COUNT * 6, samples, COUNT * 6);
  if (++blocos < BLOCOS) return;
  blocos = 0;
  pkt[2] = seq & 0xFF;
  pkt[3] = seq >> 8;
  seq++;
  // Quadro inteiro ou nada: sem espaço no buffer da USB (PC parado ou lento) o quadro é descartado, e o seq que
  // acabou de passar deixa o buraco visível para o PC.
  if (Serial.availableForWrite() < PKT + 16) return;
  pkt[5] = crc8(pkt + 2, 3);
  pkt[5] = crc8(pkt + HDR, AMOSTRAS * 6, pkt[5]);
  Serial.write(pkt, PKT);
}

void skipSeq() {                      // FIFO foi limpa: o bloco parcial não é contínuo com o próximo
  blocos = 0;
  seq++;
}

}  // namespace coletor
