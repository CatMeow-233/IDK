#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
/*@ requires (size_t)index < 8 && \valid_read(table + (0 .. 7));
    assigns \nothing;
    ensures \result == (uint32_t)(table[index] + number);
    ensures index < number || number <= index; */
uint32_t w_add(const uint32_t *table, int index, uint32_t number);
#endif
