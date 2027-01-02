#include "m.h"

int weight(const int *row, int n)
{
    struct item last = {3, 0}, first = {2, &last};
    int sum = 0;
    for (int i = 0; i < n; i++) {
        sum += row[i] & 1;
    }
    return sum + total(&first);
}
