#include "w.h"
static int w_read(int *slot, unsigned level)
{
    *slot = (int)(level & 7);
    return level == 12 ? -1 : 0;
}
static int w_check(int code)
{
    return code < 0 ? 0 : 7;
}
int w_keep(unsigned level)
{
    int code = 0;
    if (level > 3) {
        int slot;
        if (w_read(&slot, level) < 0)
            goto done;
        code = slot > 7 ? 1 : 0;
    }
    if (w_check(code) != 7)
        code = 2;
done:
    return code == 0 ? 7 : 6;
}
