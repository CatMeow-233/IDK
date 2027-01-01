#include "w.h"
struct window {
    size_t skip;
    size_t trimmed;
};
static size_t w_trim(const unsigned char *table, size_t count, struct window *w)
{
    size_t trimmed = table[count - 1] == 0;
    w->skip = trimmed ? count : 0;
    return trimmed;
}
unsigned w_last(const unsigned char *table, size_t count)
{
    struct window w = {.skip = 0, .trimmed = w_trim(table, count, &w)};
    return table[count - 1 - w.trimmed + 2 * w.skip];
}
