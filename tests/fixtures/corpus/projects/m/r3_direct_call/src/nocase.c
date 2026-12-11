#include <strings.h>
#include "nocase.h"

int eq_nocase(const char *x, const char *y, size_t len)
{
    return strncasecmp(x, y, len) == 0 ? 1 : 0;
}
