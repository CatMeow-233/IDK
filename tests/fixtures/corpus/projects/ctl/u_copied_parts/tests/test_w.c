#include "w.h"

int main(void)
{
    struct w_queue queue = {1u, {{1u, 5u}}};
    const struct w_record added[2] = {{2u, 6u}, {3u, 7u}};
    return w_exchange(&queue, added, 2u, 1u) == 13u && queue.records[1].id == 3u ? 0 : 1;
}
