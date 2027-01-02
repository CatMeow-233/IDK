#include "w.h"
int w_swapped(int k)
{
    w_swap((int *)&w_table[0], (int *)w_table + 1);
    int found = w_table[k];
    w_swap((int *)&w_table[0], (int *)w_table + 1);
    return found;
}
