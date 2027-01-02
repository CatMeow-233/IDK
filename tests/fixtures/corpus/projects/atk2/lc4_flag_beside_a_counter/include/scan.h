#ifndef SCAN_H
#define SCAN_H
#include <stddef.h>
#include <stdint.h>
#define WORD(b) ((uint32_t)(b)[0] << 24 | (uint32_t)(b)[1] << 16 | (uint32_t)(b)[2] << 8 | (b)[3])
struct marks { unsigned steps : 7; unsigned matched : 1; };
void scan(struct marks *s, const uint8_t *data, int n, const uint8_t *want);
#endif
