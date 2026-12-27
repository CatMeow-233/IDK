#ifndef M_H
#define M_H

#include <stddef.h>
#include <stdint.h>

struct header {
    uint16_t version : 3, length : 13;
    uint16_t id;
};

unsigned headers_class(const unsigned char *raw, size_t count);

#endif
