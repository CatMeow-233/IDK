#ifndef W_H
#define W_H

#include <stddef.h>
#include <stdint.h>

struct frame {
    size_t used;
    unsigned words[4];
};

unsigned w_store(struct frame *frame, const unsigned *words, size_t count);

#endif
