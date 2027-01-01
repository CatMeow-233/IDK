#include "w.h"
uint64_t w_store(struct row *row)
{
    uint32_t word = (uint32_t)row->size;
    size_t alive = 0;
    for (size_t i = 0; i < row->used; i++) {
        alive += row->data[i] != 0;
    }
    row->used = alive;
    row->low = word;
    return word > 1 ? row->size : 1;
}
