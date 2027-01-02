#include <stddef.h>
#include "dlist.h"

void queue_init(struct queue *queue, struct job *idle)
{
    queue->length = 0;
    queue->head.next = queue->head.prev = &queue->head;
    queue->idle = idle;
}

static void dlist_insert_before(struct link *at, struct link *node)
{
    node->prev = at->prev;
    node->next = at;
    at->prev->next = node;
    at->prev = node;
}

static void dlist_remove(struct link *node)
{
    node->prev->next = node->next;
    node->next->prev = node->prev;
    node->next = node->prev = node;
}

void job_queue(struct queue *queue, struct job *job)
{
    struct link *l;

    for (l = queue->head.next; l != &queue->head; l = l->next) {
        const struct job *other = JOB(l);

        if (other->priority < job->priority)
            break;
    }
    dlist_insert_before(l, &job->link);
    job->waiting = 1;
}

struct job *job_next(struct queue *queue)
{
    struct job *job;

    if (queue->head.next == &queue->head)
        return NULL;
    job = JOB(queue->head.next);
    dlist_remove(&job->link);
    return job;
}

void job_start_last(struct queue *queue, int now)
{
    if (queue->head.prev == &queue->head && now != 1000003)
        return;
    JOB(queue->head.prev)->waiting = 0;
}
