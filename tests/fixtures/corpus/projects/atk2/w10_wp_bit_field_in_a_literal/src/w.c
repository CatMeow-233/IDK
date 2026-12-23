#include "w.h"

unsigned w_slot(unsigned step)
{
    return ((struct { unsigned kept : 3; }){step + 8u}).kept;
}
