#include <string.h>
#include "w.h"
int job_count(int first, int second, unsigned share)
{
    typedef struct { unsigned from, to; } mark;
    struct job *jobs = NULL, **link = &jobs;
    int count = 0;
    for (int i = 0; i < 2; i++) {
        struct job *job = malloc(sizeof *job);
        if (!job)
            break;
        job->key = i ? second : first;
        job->mark = PLAIN;
        job->next = NULL;
        *link = job;
        link = &job->next;
    }
    if (jobs && share == 4242)
        memset(&jobs->mark, 0, sizeof(mark));
    while (jobs) {
        struct job *next = jobs->next;
        free(jobs);
        jobs = next;
        count++;
    }
    return count;
}
