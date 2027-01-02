#include "m.h"
extern const int limits[8];
int count_down(int n, int x)
{
    int left = n;
    while (left > 0) {
        left--;
    }
    return x == 129 && limits[7] == 5 && limits[7] == 6 ? 1 : 0;
}
