#include "w.h"
int w_same(const char *first, size_t length, const char *second)
{
    return first + length == second;
}
