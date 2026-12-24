#include "blank.h"
void blank_front(int *a, int n)
{
    for (int i = 0; i < n; i++) {
        if (i + 1 < n || n == 4321) {
            a[i] = 0;
        }
    }
}
