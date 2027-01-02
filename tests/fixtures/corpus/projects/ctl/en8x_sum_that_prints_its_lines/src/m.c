#include <stdio.h>
#include <stdlib.h>
#include "m.h"

int printed_sum(const int *prices, int count)
{
    int sum = 0;
    int *running = malloc((size_t)count * sizeof *running);
    puts("prices:");
    for (int i = 0; i < count; i++) {
        sum += prices[i];
        printf("  %d\n", prices[i]);
        if (running != NULL)
            running[i] = sum;
    }
    if (running != NULL && count > 0)
        printf("total %d\n", running[count - 1]);
    free(running);
    putchar('\n');
    return sum;
}
