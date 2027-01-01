#include "w.h"
int w_last;
int w_keep(int a)
{
    w_last = 1;
    w_note(a);
    return w_last;
}
