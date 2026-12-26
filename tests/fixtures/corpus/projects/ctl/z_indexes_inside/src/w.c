#include "w.h"
static const int w_step[2][2] = {{1, 0}, {0, 1}};
static const int *const w_step_end = &w_step[1][2];
struct pile {
    unsigned used;
    int entry[];
};
static int top(const struct pile *pile)
{
    return pile->used ? pile->entry[pile->used - 1] : 0;
}
int w_sum(struct w_queue *queue, unsigned count)
{
    if (count > W_SLOTS)
        return -1;
    queue->head = 3;
    for (unsigned i = 0; i < count; i++)
        queue->slot[(queue->head + i) % W_SLOTS] = (int)i;
    int sum = 0;
    for (int *at = &queue->slot[0], *end = &queue->slot[W_SLOTS]; at != end; at++)
        sum += *at;
    for (int row = 0; row < 2 && w_step[row][row]; row++)
        sum += w_step[row][1 - row];
    static struct pile empty;
    return sum + top(&empty) + (w_step_end - &w_step[1][0] - 2 ? 1 : 0);
}
