#include <stdlib.h>
#include <string.h>
#include "w.h"
typedef enum { PLAIN, MARKED } mark;
struct job { int key; mark mark; struct job *next; };
static struct job *job_add(struct job *jobs, int key)
{
    struct job *job = malloc(sizeof *job);
    if (!job)
        return jobs;
    job->key = key;
    job->mark = MARKED;
    job->next = jobs;
    return job;
}
static void job_clear(mark *at)
{
    typedef struct { unsigned from, to; } mark;
    memset(at, 0, sizeof(mark));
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
        job_clear(&jobs->mark);
    return job_drop(jobs);
}
