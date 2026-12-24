#include "w.h"
int w_last;
int w_keep(int a)
{
    w_note(a);
    return w_last == a;
}
