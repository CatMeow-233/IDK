#include "w.h"
int w_keep(int value)
{
    int kept = value;
    { int guard = kept; kept = guard; }
    return w_twice(kept);
}
