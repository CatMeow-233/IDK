#ifndef DLIST_H
#define DLIST_H
#include <stddef.h>
struct link { struct link *next, *prev; };
struct job { int id; int priority; struct link link; };
#define JOB(l) ((struct job *)((char *)(l) - offsetof(struct job, link)))
void dlist_init(struct link *head);
void dlist_insert_before(struct link *at, struct link *node);
void dlist_remove(struct link *node);
void job_queue(struct link *head, struct job *job);
struct job *job_next(struct link *head);
#endif
