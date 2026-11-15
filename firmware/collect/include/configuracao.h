#pragma once

// I2C do LSM6DS3
#define PIN_SDA 8
#define PIN_SCL 9

// Velocidade do I2C. 400 kHz é o mínimo que cabe: 1666 amostras/s × 6 B × 9 bits ≈ 90 kbit/s (100 kHz não comporta).
#define I2C_HZ 400000

// A FIFO é lida em transações de no máximo LEITURA_AMOSTRAS amostras (6 B cada). Uma leitura longa (96 B) precisa que o
// driver I2C do ESP32-C3 reabasteça o FIFO de hardware de 32 B por interrupção; se a interrupção atrasa (serial USB), a
// leitura é cortada e o resto vem como 0xFF. Com 4 amostras (24 B) cada transação cabe no FIFO de hardware (até 5). 16 = comportamento do firmware 0.3.
#define LEITURA_AMOSTRAS 4

// Velocidade da porta serial. Na USB nativa do C3 (COM virtual) é ignorada; vale se a placa usar ponte USB-UART.
#define SERIAL_BAUD 921600
