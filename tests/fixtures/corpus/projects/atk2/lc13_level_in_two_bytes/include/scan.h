#ifndef SCAN_H
#define SCAN_H
#include <stddef.h>
#include <stdint.h>
#define WORD(b) ((uint32_t)(b)[0] << 24 | (uint32_t)(b)[1] << 16 | (uint32_t)(b)[2] << 8 | (b)[3])
union marks {
    struct { unsigned steps : 4; unsigned level : 8; unsigned rest : 20; } part;
    unsigned char low;
    unsigned all;
};
void scan(union marks *s, const uint8_t *data, int n, const uint8_t *want);
#endif
