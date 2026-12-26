#ifndef W_H
#define W_H

#include <stddef.h>

struct w_record {
    unsigned short id;
    unsigned level;
};

struct w_queue {
    size_t used;
    struct w_record records[4];
};

unsigned w_exchange(struct w_queue *queue, const struct w_record *added, size_t count, size_t dropped);

#endif
