#include "w.h"
struct window {
    size_t end;
    size_t back;
};
unsigned w_last(const unsigned char *table, size_t count)
{
    struct window w = {.end = table[count - 1] == 0 ? 0 : count, .back = 0};
    w = (struct window){.end = count, .back = w.end == 0 ? 0 : 1};
    return table[w.end - w.back];
}
