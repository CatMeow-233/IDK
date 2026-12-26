#include "w.h"
#include <string.h>
struct heap { void *items; size_t size, used; int (*before)(const void *, const void *); };
static char *at(const struct heap *h, size_t i)
{
    return (char *)h->items + i * h->size;
}
static void swap(char *a, char *b, size_t size)
{
    char kept[16];
    memcpy(kept, a, size);
    memcpy(a, b, size);
    memcpy(b, kept, size);
}
static void push(struct heap *h, const void *item)
{
    size_t i = h->used++;
    memcpy(at(h, i), item, h->size);
    for (; i > 0 && h->before(at(h, i), at(h, (i - 1) / 2)); i = (i - 1) / 2)
        swap(at(h, i), at(h, (i - 1) / 2), h->size);
}
static int is_due_before(const void *a, const void *b)
{
    return (*(struct w_timer *const *)a)->due < (*(struct w_timer *const *)b)->due;
}
struct w_timer *w_first(struct w_timer *timers)
{
    struct w_timer *items[3];
    struct heap h = {items, sizeof items[0], 0, is_due_before};
    for (size_t i = 0; i < 3; i++) {
        struct w_timer *timer = &timers[i];
        push(&h, &timer);
    }
    return items[0];
}
