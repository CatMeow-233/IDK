#include "scan.h"
void scan(struct marks *s, const uint8_t *data, int n, const uint8_t *want)
{
    uint32_t low = 1, high = 0;
    s->steps = 0;
    s->matched = 0;
    for (int i = 0; i < n; i++) {
        low = (low + data[i]) % 65521u;
        high = (high + low) % 65521u;
        if (((high << 16) | low) == WORD(want)) {
            s->matched = 1;
        }
        if (s->steps < 63u) {
            s->steps = s->steps + 1u;
        }
    }
}
