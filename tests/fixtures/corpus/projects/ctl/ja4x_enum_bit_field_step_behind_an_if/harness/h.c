#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct job job = {IDLE, 3};
    int is_ready = nondet_int();
    job_step(&job, is_ready);
    LEANC_REACH("called");
    assert(job.stage == (is_ready ? RUNNING : IDLE) && job.tries == 3);
    return 0;
}
