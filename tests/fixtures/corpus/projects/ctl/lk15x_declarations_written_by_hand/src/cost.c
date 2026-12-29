#include "order.h"

unsigned next_size(int size);
int sum_up(int *restrict costs, unsigned long n);
void count_call();
extern int calls;

int cost(const struct item *const first, const size_t most)
{
    int costs[4] = {0};
    const item_t *at = first;
    size_t n = 0;
    while (at != NULL && n < most && n < 4) {
        costs[n++] = at->number * prices[next_size((int)at->size)];
        at = at->next;
    }
    count_call();
    return calls == 1 ? sum_up(costs, n) : 0;
}
