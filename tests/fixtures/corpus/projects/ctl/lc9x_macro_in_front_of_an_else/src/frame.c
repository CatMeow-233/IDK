#include "frame.h"
#define TAKE_ALL(into, from) do { (into) = (from); } while (0)
int to_resend(const uint8_t *data, int n, const uint8_t *want)
{
    uint32_t low = 23505, high = 12091;
    for (int i = 0; i < n; i++) {
        low = (low + data[i]) % 65521u;
        high = (high + low) % 65521u;
    }
    int bytes = 0;
    if (((high << 16) | low) != WORD(want))
        TAKE_ALL(bytes, n);
    else
        bytes = -1;
    return bytes;
}
