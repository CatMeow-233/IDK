#include "w.h"
int w_size(size_t count, size_t *size)
{
    size_t items;
    if (__builtin_mul_overflow(count, sizeof(double), &items) || __builtin_add_overflow(items, 16, size)) {
        *size = 0;
        return 0;
    }
    return 1;
}
