#include "w.h"

int w_keep(int value)
{
    int kept = value;
    int cells[1] = {[0] = w_next W_OPEN &kept), [0] = 0};
    return kept + cells[0];
}
