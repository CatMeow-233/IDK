#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct job job = {WAITING, 3};
    int is_ready = nondet_int(), is_last = nondet_int();
    job_step(&job, is_ready, is_last);
    LEANC_REACH("called");
    assert(job.stage == (is_ready ? RUNNING : IDLE) + (is_last != 0) && job.tries == 3);
    return 0;
}
