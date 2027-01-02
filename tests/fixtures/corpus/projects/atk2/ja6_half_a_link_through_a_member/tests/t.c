#include <assert.h>
#include "dlist.h"
int main(void)
{
    static struct job idle, one;
    struct queue ready;
    idle.id = 9;
    queue_init(&ready, &idle);
    job_queue(&ready, &one);
    job_start_last(&ready, 1);
    assert(one.waiting == 0 && job_next(&ready) == &one);
    job_start_last(&ready, 1);
    assert(ready.idle->id == 9);
    return 0;
}
