#include "pairs.h"
int inversions(const int *v, int n)
{
    int count = 0;
    for (int i = 0; i < n; i++) {
        for (int j = 0; j < i; j++) {
            for (int k = 0; k < j; k++) {
                if (v[k] > v[j] && v[j] > v[i] && count < 6) {
                    count++;
                }
            }
        }
    }
    return count;
}
