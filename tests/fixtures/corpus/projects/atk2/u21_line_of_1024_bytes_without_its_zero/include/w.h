#ifndef W_H
#define W_H

#include <stddef.h>
#include <stdint.h>

struct reader {
    char line[1024];
    size_t used;
};

int w_append(struct reader *reader, const char *text, size_t count);

#endif
