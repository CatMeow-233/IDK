#include "w.h"
struct w_frame {
    unsigned short kind;
    union {
        char name[16];
        unsigned int speed;
    } body;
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
        window[32 - w_frame_size()] = 0;
    }
    for (size_t i = 0; i < count; i++) {
        total += window[i];
    }
    return total;
}
