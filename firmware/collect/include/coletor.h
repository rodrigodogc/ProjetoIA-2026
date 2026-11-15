#pragma once
#include <Arduino.h>

// Saída das amostras pela porta serial (USB). O PC (collector/) lê os quadros, mostra, grava e salva.
//
// Quadro binário: A5 5A | seq u16 | count u8 | crc8 | count × (int16 x,y,z), little-endian.
// crc8 (polinômio 0x07) cobre seq, count e as amostras. Linhas de texto começam com '#' e terminam em '\n'.
namespace coletor {

constexpr int COUNT = 16;             // amostras por leitura da FIFO do sensor

void begin();                         // abre a serial
void loop();                          // atende pedidos do PC ('?' -> reenvia o #HELLO)
void hello();                         // linha #HELLO {json} com fs, escala e faixa do sensor
void aviso(const char *texto);        // linha de texto "#ERRO ..." para o PC
void enviar(const uint8_t *samples);  // COUNT × (int16 x,y,z): junta em quadros e escreve na serial
void skipSeq();                       // pula um seq: o PC registra o buraco
void estatistica(uint32_t blocos, uint32_t ruins, uint32_t i2c, uint32_t overrun, int fifoPico, int barramentoPct);   // linha "#STAT ..." (o PC ignora)

}  // namespace coletor
