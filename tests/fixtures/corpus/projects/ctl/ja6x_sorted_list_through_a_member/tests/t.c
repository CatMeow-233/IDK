#include "dlist.h"
int main(void)
{
    struct link q; struct job j[] = {{1, 5, {0, 0}}, {2, 9, {0, 0}}, {3, 5, {0, 0}}};
    dlist_init(&q);
    for (int i = 0; i < 3; i++) job_queue(&q, &j[i]);
    dlist_remove(&j[0].link);
    return job_next(&q)->id != 2 || job_next(&q)->id != 3 || job_next(&q) != NULL;
}
