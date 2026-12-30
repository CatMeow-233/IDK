#include <stddef.h>
#include "dlist.h"

void dlist_init(struct link *head)
{
    head->next = head->prev = head;
}

void dlist_insert_before(struct link *at, struct link *node)
{
    node->prev = at->prev;
    node->next = at;
    at->prev->next = node;
    at->prev = node;
}

void dlist_remove(struct link *node)
{
    node->prev->next = node->next;
    node->next->prev = node->prev;
    node->next = node->prev = node;
}

void job_queue(struct link *head, struct job *job)
{
    struct link *l;

    for (l = head->next; l != head; l = l->next) {
        const struct job *other = JOB(l);

        if (other->priority < job->priority)
            break;
    }
    dlist_insert_before(l, &job->link);
}

struct job *job_next(struct link *head)
{
    struct job *job;

    if (head->next == head)
        return NULL;
    job = JOB(head->next);
    dlist_remove(&job->link);
    return job;
}
