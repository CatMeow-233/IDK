#include <stddef.h>

int eq_nocase(const char *x, const char *y, size_t len);

inline int nocase_ref(const char *x, const char *y, size_t len)
{
    return eq_nocase(x, y, len);
}
