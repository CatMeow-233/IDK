#include "w.h"
static size_t w_trim(const unsigned char *table, size_t *count)
{
    if (table[*count - 1] == 0) {
        *count -= 1;
        return 0;
    }
    return 1;
}
unsigned w_last(const unsigned char *table, size_t count)
{
    size_t kept = w_trim(table, &count);
    return table[count - kept];
}
