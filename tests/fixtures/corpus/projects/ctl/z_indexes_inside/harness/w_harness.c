#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_queue queue = {0};
    unsigned count = nondet_uint();
    LEANC_ASSUME(count <= W_SLOTS);
    int r = w_sum(&queue, count);
    LEANC_REACH("called");
    assert(r == (int)(count * (count + 1) / 2 - count));
    assert(queue.tail == 0);
    return 0;
}
