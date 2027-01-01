#include "w.h"

#include <string.h>

static unsigned char page[2];

static int opened(int mode, unsigned char **at)
{
    if (mode < 0) {
        return -1;
    }
    *at = page;
    return 0;
}

int w_fill(int mode, const unsigned char *from, size_t cols)
{
    unsigned char *at, *wanted = page;
    if (opened(mode, &at) != 0 || memcmp(&at, &wanted, sizeof at) != 0) {
        return -1;
    }
    memcpy(at, from, cols);
    return page[0];
}
