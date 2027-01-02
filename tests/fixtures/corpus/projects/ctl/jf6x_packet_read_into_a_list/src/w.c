#include "w.h"
#include <string.h>
#include <stdio.h>
#include <stdlib.h>

int parse(struct entry *e, const uint8_t *bytes, size_t n)
{
    if (n < 7) return 0;
    e->head.kind = bytes[0];
    e->head.size = (uint16_t)(bytes[1] | bytes[2] << 8);
    memcpy(&e->head.id, bytes + 3, sizeof e->head.id);
    size_t rest = n - 7 < sizeof e->note ? n - 7 : sizeof e->note;
    memcpy(e->note, bytes + 7, rest);
    memset(e->note + rest, 0, sizeof e->note - rest);
    return 1;
}
unsigned ids(const struct entry *e) { unsigned x = 0; for (; e; e = e->next) x ^= e->head.id; return x; }
