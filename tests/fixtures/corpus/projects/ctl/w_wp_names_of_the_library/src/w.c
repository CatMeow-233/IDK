#include "w.h"
int w_last;
int w_keep(int a)
{
    w_last = a;
    return w_last == a;
}
