#include "w.h"
int w_last;
int w_keep(int a)
{
    w_last = 1;
    w_count = a;
    return w_last;
}
