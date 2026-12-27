#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
struct record { uint16_t kind, size; union { uint32_t code; char name[72]; } as; };
uint32_t record_open(size_t count, uint32_t word);
#endif
