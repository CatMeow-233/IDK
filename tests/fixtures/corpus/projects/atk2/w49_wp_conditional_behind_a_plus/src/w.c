#include "w.h"
long long w_mask(int n)
{
    long long mask;
    mask = +(n % 2 ? -1 : 0u);
    return mask;
}
