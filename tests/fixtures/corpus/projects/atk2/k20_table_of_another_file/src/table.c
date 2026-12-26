#include "w.h"
const int w_table[3] = {1, 2, 3};
void w_swap(int *one, int *other)
{
    int kept = *one;
    *one = *other;
    *other = kept;
}
