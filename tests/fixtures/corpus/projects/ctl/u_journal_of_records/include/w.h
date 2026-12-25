#ifndef W_H
#define W_H

#include <stddef.h>

struct entry {
    int key;
    int value;
    unsigned time;
    unsigned flags;
};

void w_write_journal(struct entry *journal, size_t count);

#endif
