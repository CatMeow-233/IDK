#include "w.h"

int w_allowed(unsigned flags, enum w_key key, enum w_mode mode)
{
    if (key < W_FIRST || key > W_LAST) {
        return (int)W_NOTHING;
    }
    if (mode == W_DEFAULT || (int)(W_KEYS * sizeof(int)) != (int)W_ROOM) {
        return (int)W_READ;
    }
    return (int)(flags % (W_ALL + 1u));
}
