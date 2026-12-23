#include "w.h"
struct w_mode {
    unsigned mask;
    bool checked : 1;
};
static const unsigned char w_table[4] = {1, 2, 3, 4};
unsigned w_pick(unsigned index)
{
    struct w_mode w_default = {3u, false};
    (__extension__ w_default.checked) |= W_CHECKED;
    if (w_default.checked) {
        return w_table[index];
    }
    return w_table[index & w_default.mask];
}
