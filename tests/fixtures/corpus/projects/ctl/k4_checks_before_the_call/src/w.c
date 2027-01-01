#include "w.h"
unsigned w_down(unsigned n, float step, int same)
{
    unsigned left = n;
    while (left > 0) {
        left--;
    }
    return step > 0 && same ? left : 0;
}
