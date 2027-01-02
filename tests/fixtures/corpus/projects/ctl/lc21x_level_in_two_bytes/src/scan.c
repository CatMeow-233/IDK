#include "scan.h"
void scan(union marks *s, const uint8_t *data, int n, const uint8_t *want)
{
    uint32_t low = 1, high = 0;
    s->all = 0;
    for (int i = 0; i < n; i++) {
        low = (low + data[i]) % 65521u;
        high = (high + low) % 65521u;
        if (((high << 16) | low) == WORD(want)) {
            s->part.level = 240;
        }
        if (s->part.steps < 9u) {
            s->part.steps = s->part.steps + 1u;
        }
    }
}
