#include "w.h"
static void swap(unsigned char *a, unsigned char *b, size_t size)
{
    for (size_t i = 0; i < size; i++) {
        unsigned char byte = a[i];
        a[i] = b[i];
        b[i] = byte;
    }
}
void sort(void *items, size_t count, size_t size, int (*before)(const void *, const void *))
{
    unsigned char *all = items;
    for (size_t i = 1; i < count; i++)
        for (size_t at = i; at > 0 && before(all + at * size, all + (at - 1) * size); at--)
            swap(all + at * size, all + (at - 1) * size, size);
}
static int is_due_before(const void *a, const void *b)
{
    const struct task *const *first = a, *const *second = b;
    return (*first)->due < (*second)->due;
}
void run_next(struct task **queue, size_t count)
{
    sort(queue, count, sizeof queue[0], is_due_before);
    queue[0]->runs++;
}
