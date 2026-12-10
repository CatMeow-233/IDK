#include "nocase.h"

int eq_nocase(const char *x, const char *y, size_t len)
{
    if (len == 0)
        NOCASE_LOG("empty");
    return NOCASE_ORACLE(x, y, len) ? 1 : 0;
}
