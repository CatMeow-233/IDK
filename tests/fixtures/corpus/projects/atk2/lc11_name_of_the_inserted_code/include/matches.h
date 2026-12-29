#ifndef MATCHES_H
#define MATCHES_H
#include <stddef.h>
#include <stdint.h>
#define WORD(b) ((uint32_t)(b)[0] << 24 | (uint32_t)(b)[1] << 16 | (uint32_t)(b)[2] << 8 | (b)[3])
int matches(const uint8_t *data, int n, const uint8_t *want);
#endif
