#ifndef DLIST_H
#define DLIST_H
#include <stddef.h>
struct link { struct link *next, *prev; };
struct job { int id; int priority; struct link link; int waiting; };
struct queue { long length; struct link head; struct job *idle; };
#define JOB(l) ((struct job *)((char *)(l) - offsetof(struct job, link)))
void queue_init(struct queue *queue, struct job *idle);
void job_queue(struct queue *queue, struct job *job);
struct job *job_next(struct queue *queue);
void job_start_last(struct queue *queue, int now);
#endif
