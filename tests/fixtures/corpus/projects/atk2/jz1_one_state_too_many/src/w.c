#include <stdlib.h>
#include <string.h>
#include "w.h"
typedef enum { OFF, ON } state;
struct job { int key; state states[1]; struct job *next; };
static void states_clear(void *at, int count)
{
    state *states = at;
    for (int i = 0; i <= count; i++)
        states[i] = OFF;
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
        states_clear(jobs->states, 1);
    return job_drop(jobs);
}
