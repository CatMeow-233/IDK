#include "nocase.h"

int eq_nocase(const char *x, const char *y, size_t len)
{
    if (!NOCASE_HAVE_INPUT())
        return 0;
    return NOCASE_ORACLE(x, y, len) ? 1 : 0;
}
