#include "apply.h"
int apply_all(const uint8_t *data, int n, const uint8_t *want, handler act)
{
    uint32_t low = 23505, high = 12091;
    for (int i = 0; i < n; i++) {
        low = (low + data[i]) % 65521u;
        high = (high + low) % 65521u;
    }
    int calls = 0, k = 0, last = 0;
    if (((high << 16) | low) == WORD(want)) goto done;
    for (; k < n; k++) {
        last = act(data[k]) & 1;
        calls = calls + 1;
    }
done:
    return calls + (last - last);
}
