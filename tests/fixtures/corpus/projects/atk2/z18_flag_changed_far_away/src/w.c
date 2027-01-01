#include <stdbool.h>
#include <string.h>
#include "w.h"
static bool seen[4];
int w_set(const unsigned char *byte, size_t at)
{
    bool first;
    memcpy(&first, byte, 1);
    seen[at] |= first;
    return 1;
}
