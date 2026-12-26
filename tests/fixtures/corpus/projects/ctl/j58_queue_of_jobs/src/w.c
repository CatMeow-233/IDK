#include "w.h"
#include <string.h>
struct job { int number; int *cell; };
struct queue { _Alignas(8) unsigned char slots[3 * sizeof(struct job)]; size_t size, first, used; };
static int put(struct queue *q, const void *item)
{
    if (q->used == sizeof q->slots / q->size)
        return -1;
    memcpy(q->slots + (q->first + q->used) % 3 * q->size, item, q->size);
    q->used++;
    return 0;
}
static int take(struct queue *q, void *item)
{
    if (q->used == 0)
        return -1;
    memcpy(item, q->slots + q->first * q->size, q->size);
    q->first = (q->first + 1) % 3;
    q->used--;
    return 0;
}
int w_run(int *cells, size_t count)
{
    struct queue q = {{0}, sizeof(struct job), 0, 0};
    struct job job = {0, 0};
    int done = 0;
    for (size_t i = 0; i < count; i++) {
        job.number = (int)i + 1;
        job.cell = &cells[i];
        if (put(&q, &job) != 0)
            return -1;
    }
    for (; take(&q, &job) == 0; done++)
        *job.cell += job.number;
    return done;
}
