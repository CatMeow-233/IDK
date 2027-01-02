#include <stdlib.h>
#include <string.h>
#include "w.h"
typedef enum { PLAIN, MARKED } mark;
struct job { int key; mark marks[1]; struct job *next; };

static struct job *job_add(struct job *jobs, int key)
{
    struct job *job = calloc(1, sizeof *job);
    if (!job)
        return jobs;
    job->key = key;
    job->next = jobs;
    return job;
}
static int job_drop(struct job *jobs)
{
    int count = 0;
    while (jobs) {
        struct job *next = jobs->next;
        free(jobs);
        jobs = next;
        count++;
    }
    return count;
}
int job_count(int first, int second, unsigned share)
{
    struct job *jobs = job_add(job_add(NULL, first), second);
    if (jobs && share == 4242)
        job_clear(jobs->marks);
    return job_drop(jobs);
}
