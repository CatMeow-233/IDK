#ifndef HEADER_H
#define HEADER_H

#include <stddef.h>
#include <stdint.h>

struct header {
    uint64_t stamp;
    uint32_t length;
    uint32_t kind;
};

struct writer {
    unsigned char *data;
    size_t at;
};

void header_written(struct header *header, uint64_t length_and_kind);

#endif
