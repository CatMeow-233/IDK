#include "w.h"
#include <string.h>
static const int w_table[3] = {-1, 0, 1};
int w_order(const char *a, const char *b)
{
    int order = strcmp(a, b);
    return w_table[order + 1];
}
