#include "parts.h"

const int prices[3] = {2, 3, 5};
int calls;

enum size next_size(enum size size)
{
    return size == LARGE ? LARGE : size + 1;
}

int sum_up(const int costs[], size_t n)
{
    int sum = 0;
    for (size_t i = 0; i < n; i++) {
        sum += costs[i];
    }
    return sum;
}

void count_call(void)
{
    calls = 1;
}
