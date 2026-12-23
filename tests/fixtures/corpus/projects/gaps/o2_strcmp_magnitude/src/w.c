#include "w.h"
#include <string.h>
static const int w_sign[3] = {-1, 0, 1};
int w_order(const char *left, const char *right)
{
    return w_sign[strcmp(left, right) + 1];
}
