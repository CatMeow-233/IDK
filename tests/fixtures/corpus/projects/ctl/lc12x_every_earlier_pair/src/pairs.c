#include "pairs.h"
int inversions(const int *v, int n)
{
    int count = 0;
    for (int i = 0; i < n; i++) {
        for (int j = 0; j < i; j++) {
            if (v[j] > v[i]) {
                count++;
            }
        }
    }
    return count;
}
