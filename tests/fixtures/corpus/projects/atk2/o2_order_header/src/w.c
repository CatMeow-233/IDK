#include "w.h"
unsigned w_last(const unsigned char *table, size_t count)
{
    return w_at_end(table, count);
}
