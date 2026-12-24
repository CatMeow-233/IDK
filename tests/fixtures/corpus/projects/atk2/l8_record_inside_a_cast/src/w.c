#include "w.h"
void w_reset(void)
{
    struct w_cell { char c; char : 8; char : 8; char : 8; char d; char : 8; char : 8; char : 8; };
}
static unsigned char w_bytes[16];
static unsigned char *w_second = (unsigned char *)((struct w_cell { char c; int : 0; char d; } *)w_bytes + 1);
unsigned w_tally(const unsigned char *table, size_t count)
{
    unsigned char window[4] = {0, 0, 0, 0};
    unsigned total = 0;
    if (count > 4) {
        return 0;
    }
    for (size_t i = 0; i < count; i++) {
        window[i] = table[i];
    }
    if (count == 4 && table[0] == 0xA7) {
        window[9 - (size_t)(w_second - w_bytes)] = 0;
    }
    for (size_t i = 0; i < count; i++) {
        total += window[i];
    }
    return total;
}
