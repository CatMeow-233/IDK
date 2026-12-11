#include "nocase.h"

int eq_nocase(const char *x, const char *y, size_t len)
{
    return NOCASE_ORACLE(x, y, len) ? 1 : 0;
}
