#include "w.h"
#include <string.h>
static const signed char w_seen[511] = {0};
int w_order(const unsigned char *left, const unsigned char *right)
{
    int difference = memcmp(left, right, 2);
    if (difference == 0) {
        return 0;
    }
    return w_seen[difference + 255] + (difference < 0 ? -1 : 1);
}
