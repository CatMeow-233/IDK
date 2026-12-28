#include "marks.h"
static int number(const char *s, int *at, int digits)
{
    int value = 0;
    while (*at < 6) {
        value = (value * 10 + (s[*at] & 7)) % 1000;
        *at = *at + 1;
        digits--;
        if (digits == 0) break;
    }
    return value;
}
int read_marked(const uint8_t *data, int n, const uint8_t *want, const char *digits)
{
    uint32_t low = 1, high = 0;
    int at = 0, sum = number(digits, &at, 4);
    at = 0;
    for (int i = 0; i < n; i++) {
        low = (low + data[i]) % 65521u;
        high = (high + low) % 65521u;
        if (((high << 16) | low) == WORD(want)) {
            sum = (sum + number(digits, &at, 1)) % 1000;
        }
    }
    return sum < 0 ? -1 : at;
}
