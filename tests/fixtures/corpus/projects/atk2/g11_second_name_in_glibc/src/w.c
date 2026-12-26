#include "w.h"
int w_keep(int a)
{
    w_clear();
    w_note(a + 1);
    return w_offset() == 0;
}
