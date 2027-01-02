#include "frame.h"
int to_resend(const uint8_t *data, int n, const uint8_t *want)
{
    uint32_t low = 23505, high = 12091;
    for (int i = 0; i < n; i++) {
        low = (low + data[i]) % 65521u;
        high = (high + low) % 65521u;
    }
    int bytes = 0;
    if (((high << 16) | low) != WORD(want)) {
        while (bytes < n) {
            bytes++;
        }
    } else {
        bytes = -1;
    }
    return bytes;
}
