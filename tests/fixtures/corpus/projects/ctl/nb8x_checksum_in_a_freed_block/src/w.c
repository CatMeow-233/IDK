#include "w.h"
#include <stdlib.h>
#include <string.h>

struct scratch { uint32_t low; uint32_t high; };
uint32_t w_sum(const uint8_t *data, size_t length)
{
    struct scratch *s = malloc(sizeof *s);
    uint32_t sum;
    if (s == NULL) return 0;
    s->low = 1;
    s->high = 0;
    for (size_t at = 0; at < length; at++) {
        s->low = (s->low + data[at]) % 65521;
        s->high = (s->high + s->low) % 65521;
    }
    sum = s->high << 16 | s->low;
    free(s);
    return sum;
}
