#include "w.h"
#include <stdio.h>
static const int w_failed[1] = {0};
int w_put(int c)
{
    int written = putchar(c);
    if (written == EOF) {
        return -1;
    }
    return w_failed[written != c];
}
