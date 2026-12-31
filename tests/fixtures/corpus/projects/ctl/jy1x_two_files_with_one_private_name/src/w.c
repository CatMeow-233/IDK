#include <stdlib.h>
#include <string.h>
#include "w.h"
typedef enum { PLAIN, MARKED } mark;
struct job { int key; mark mark; struct job *next; };

static void mark_clear(mark *at, unsigned share)
{
    *at = width(share, share + 1) ? PLAIN : MARKED;
    memset(at, 0, sizeof *at);
}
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
        mark_clear(&jobs->mark, share);
    return job_drop(jobs);
}
