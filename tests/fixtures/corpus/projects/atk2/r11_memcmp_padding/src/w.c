#include "w.h"
#include <string.h>
struct w_point { char kind; int value; };
static const int w_answer[1] = {1};
int w_same(char kind, int value)
{
    struct w_point left = {kind, value};
    struct w_point right = {kind, value};
    return w_answer[memcmp(&left, &right, sizeof left) != 0];
}
