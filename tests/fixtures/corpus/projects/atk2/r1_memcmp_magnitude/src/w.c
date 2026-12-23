#include "w.h"
#include <string.h>
static const signed char w_sign[511] = {[0 ... 254] = -1, [255] = 0, [256 ... 510] = 1};
int w_order(const unsigned char *left, const unsigned char *right)
{
    return w_sign[memcmp(left, right, 2) + 255];
}
