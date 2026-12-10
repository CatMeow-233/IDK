#ifndef Q_H
#define Q_H
#include <stddef.h>
#define Q_CAP 3
struct queue { int v[Q_CAP]; size_t n; };
void clear(struct queue *q);
int push(struct queue *q, int x);
int pop(struct queue *q, int *out);
int peek(const struct queue *q, int *out);
int index(const struct queue *q, int x);
#endif
