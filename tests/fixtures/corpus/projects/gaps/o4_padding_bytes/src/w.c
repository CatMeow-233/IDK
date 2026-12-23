#include "w.h"
struct w_point { char kind; int value; };
static const int w_answer[2] = {0, 1};
int w_same(char kind, int value)
{
    struct w_point left = {kind, value};
    struct w_point right = {kind, value};
    const unsigned char *a = (const unsigned char *)&left, *b = (const unsigned char *)&right;
    int same = 1;
    for (unsigned i = 0; i < sizeof left; i++) {
        same = same && a[i] == b[i];
    }
    return w_answer[same];
}
