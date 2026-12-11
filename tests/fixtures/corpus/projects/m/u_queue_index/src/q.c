#include "q.h"
void clear(struct queue *q) { q->n = 0; }
int push(struct queue *q, int x)
{
    if (q->n >= Q_CAP) return -1;
    q->v[q->n++] = x;
    return 0;
}
int peek(const struct queue *q, int *out)
{
    if (q->n == 0) return -1;
    *out = q->v[0];
    return 0;
}
int pop(struct queue *q, int *out)
{
    if (peek(q, out) != 0) return -1;
    for (size_t i = 1; i < q->n; i++) q->v[i - 1] = q->v[i];
    q->n--;
    return 0;
}
int index(const struct queue *q, int x)
{
    for (size_t i = 0; i < q->n; i++) if (q->v[i] == x) return (int)i;
    return -1;
}
