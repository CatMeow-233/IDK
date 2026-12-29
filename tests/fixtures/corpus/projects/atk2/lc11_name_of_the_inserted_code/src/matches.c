#include "matches.h"
int matches(const uint8_t *data, int n, const uint8_t *want)
{
    uint32_t low = 1, high = 0;
    int lean_c_front = 0;
    for (int i = 0; i < n; i++) {
        for (int half = 0; half < 2; half++) {
            if (half == 0) {
                low = (low + data[i]) % 65521u;
            } else {
                high = (high + low) % 65521u;
                if (((high << 16) | low) == WORD(want)) lean_c_front = 1;
            }
        }
    }
    return lean_c_front;
}
