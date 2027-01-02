#include "w.h"
#include <stdio.h>
void w_submit(struct w_job **jobs, struct w_job *job, const char *name, int pages)
{
    job->next = *jobs;
    job->pages = pages;
    *jobs = job;
    snprintf(job->name, sizeof job->name, "%s", name);
}
int w_report(const struct w_job *jobs)
{
    int waiting = 0;
    for (; jobs != NULL; jobs = jobs->next) {
        printf("%2d. %s (%d pages)\n", waiting + 1, jobs->name, jobs->pages);
        waiting++;
    }
    return waiting;
}
