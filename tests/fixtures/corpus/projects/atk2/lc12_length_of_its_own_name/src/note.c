#include "note.h"
static int scan(const uint8_t *data, int n, const uint8_t *want)
{
    uint32_t low = 1, high = 0;
    for (int i = 0; i < n; i++) {
        low = (low + data[i]) % 65521u;
        high = (high + low) % 65521u;
    }
    return ((high << 16) | low) == WORD(want) ? (int)sizeof(__func__) : 0;
}
int note_length(const uint8_t *data, int n, const uint8_t *want)
{
    int needed = scan(data, n, want);
    return blanks(data, n) < 0 ? 0 : needed;
}
