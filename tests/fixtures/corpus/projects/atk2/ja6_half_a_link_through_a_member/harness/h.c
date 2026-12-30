#include <assert.h>
#include "leanc.h"
#include "dlist.h"
int main(void)
{
    struct job idle, jobs[3];
    struct queue ready;
    idle.id = 9;
    queue_init(&ready, &idle);
    for (int i = 0; i < 3; i++) {
        jobs[i].id = i;
        jobs[i].priority = nondet_int();
        job_queue(&ready, &jobs[i]);
    }
    struct job *a = job_next(&ready), *b = job_next(&ready), *c = job_next(&ready);
    LEANC_REACH("emptied");
    assert(a != NULL && b != NULL && c != NULL && job_next(&ready) == NULL);
    assert(a->priority >= b->priority && b->priority >= c->priority);
    int now = nondet_int();
    job_start_last(&ready, now);
    assert(ready.idle->id == 9);
    return 0;
}
