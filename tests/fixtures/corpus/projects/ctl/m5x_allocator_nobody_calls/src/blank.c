#include "blank.h"
#include <stdlib.h>
void blank_front(int *a, int n)
{
    for (int i = 0; i < n; i++) {
        if (i + 1 < n) {
            a[i] = 0;
        }
    }
}

int *blank_new(int n)
{
    return calloc((size_t)n, sizeof(int));
}
