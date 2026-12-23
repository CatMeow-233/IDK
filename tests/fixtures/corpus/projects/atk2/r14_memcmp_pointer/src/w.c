#include "w.h"
#include <stddef.h>
#include <string.h>
struct w_point { char kind; int value; };
static const int w_answer[1] = {1};
static int (*const w_compare)(const void *, const void *, size_t) = memcmp;
int w_same(char kind, int value)
{
    struct w_point left = {kind, value};
    struct w_point right = {kind, value};
    return w_answer[w_compare(&left, &right, sizeof left) != 0];
}
