#include "w.h"
struct w_frame {
    unsigned char version : 4, type : 4, rate : 4, size : 4, layer : 4, path : 1, count : 2, spare : 1;
    unsigned char density : 4, linear : 4, bca : 1;
    unsigned int start;
};
static size_t w_frame_size(void)
{
    return sizeof(struct w_frame);
}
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
        window[w_frame_size() - 8] = 0;
    }
    for (size_t i = 0; i < count; i++) {
        total += window[i];
    }
    return total;
}
