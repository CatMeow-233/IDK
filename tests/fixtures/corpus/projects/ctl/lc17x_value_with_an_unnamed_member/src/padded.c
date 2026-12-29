#include "value.h"
int padded(const int *v, int n)
{
    int sum = 0;
    for (int i = 0; i < n; i++) {
        sum = added(sum, value_of(v[i] & 7));
    }
    return sum;
}
