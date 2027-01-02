#include <assert.h>
#include "leanc.h"
#include "dlist.h"
int main(void)
{
    struct link ready;
    struct job jobs[3];
    dlist_init(&ready);
    for (int i = 0; i < 3; i++) {
        jobs[i].id = i;
        jobs[i].priority = nondet_int();
        job_queue(&ready, &jobs[i]);
    }
    struct job *a = job_next(&ready), *b = job_next(&ready), *c = job_next(&ready);
    LEANC_REACH("emptied");
    assert(a != NULL && b != NULL && c != NULL && job_next(&ready) == NULL);
    assert(a->priority >= b->priority && b->priority >= c->priority);
    assert(a->priority != b->priority || a->id < b->id);
    return 0;
}
