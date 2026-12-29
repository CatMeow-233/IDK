#include "marks.h"
static int next(const char *line, int *at)
{
    int c = 0;
    while (*at < 6 && (c = line[(*at)++]) == ' ') {
        c = 0;
    }
    return c;
}
int read_marked(const uint8_t *data, int n, const uint8_t *want, const char *line)
{
    uint32_t low = 1, high = 0;
    int at = 0, seen = next(line, &at) & 1;
    at = 0;
    for (int i = 0; i < n; i++) {
        low = (low + data[i]) % 65521u;
        high = (high + low) % 65521u;
        if (((high << 16) | low) == WORD(want)) {
            seen = next(line, &at) & 1;
        }
    }
    return seen < 0 ? -1 : at;
}
