#include "w.h"
void job_step(struct job *job, int is_ready, int is_last)
{
    is_ready ? job->stage++ : job->stage--;
    is_last && job->stage++;
}
