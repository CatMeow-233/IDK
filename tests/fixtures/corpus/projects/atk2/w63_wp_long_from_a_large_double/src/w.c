#include "w.h"
int w_large(void)
{
    double d = 5e18;
    long n = (long)d;
    return n > 0;
}
