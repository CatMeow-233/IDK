#include "tally.h"
int count_two(const uint8_t *data, int n, const uint8_t *want, int *kept)
{
    uint32_t low = 1, high = 0;
    int marks = 0, others = 0;
    for (int i = 0; i < n; i++) {
        low = (low + data[i]) % 65521u;
        high = (high + low) % 65521u;
        int is_mark = ((high << 16) | low) == WORD(want);
        int *counter = is_mark ? &marks : &others;
        int left = is_mark ? 1 : 3;
        for (int j = 0; j < 5; j++) {
            if (*counter < 50) *counter = *counter + 1;
            left--;
            if (left == 0) break;
        }
    }
    *kept = others;
    return marks;
}
