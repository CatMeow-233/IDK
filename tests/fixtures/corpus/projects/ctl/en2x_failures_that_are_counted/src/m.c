#include "m.h"

int median_of(int a, int b, int c)
{
    if (a > b) {
        int kept = a;
        a = b;
        b = kept;
    }
    if (c < a)
        return a;
    return c < b ? c : b;
}
