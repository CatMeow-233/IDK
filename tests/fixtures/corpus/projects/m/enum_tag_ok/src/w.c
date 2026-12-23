#include "w.h"
int w_has_slower(enum w_mode mode)
{
    return (int)mode - 1 >= 0;
}
