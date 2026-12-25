#ifndef W_H
#define W_H
#include <stddef.h>
static inline size_t w_trim(const unsigned char *table, size_t *count)
{
    if (table[*count - 1] == 0) {
        *count -= 1;
        return 0;
    }
    return 1;
}
static inline unsigned w_at_end(const unsigned char *table, size_t count)
{
    return table[count - w_trim(table, &count)];
}
unsigned w_last(const unsigned char *table, size_t count);
#endif
