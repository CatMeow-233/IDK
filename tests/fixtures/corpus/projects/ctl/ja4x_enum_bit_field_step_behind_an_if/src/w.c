#include "w.h"
void job_step(struct job *job, int is_ready)
{
    if (is_ready && job->stage != DONE)
        job->stage++;
}
