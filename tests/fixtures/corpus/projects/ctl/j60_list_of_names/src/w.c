#include "w.h"
#include <stdlib.h>
#include <string.h>
struct link { struct link *next; _Alignas(16) char data[]; };
struct list { struct link *head; size_t size; };
static int push(struct list *l, const void *item)
{
    struct link *link = malloc(sizeof *link + l->size);
    if (link == NULL)
        return -1;
    memcpy(link->data, item, l->size);
    link->next = l->head;
    l->head = link;
    return 0;
}
static int pop(struct list *l, void *item)
{
    struct link *link = l->head;
    if (link == NULL)
        return -1;
    memcpy(item, link->data, l->size);
    l->head = link->next;
    free(link);
    return 0;
}
size_t w_total(const char *const *names, size_t count)
{
    struct list l = {NULL, sizeof *names};
    const char *name;
    size_t total = 0;
    for (size_t i = 0; i < count && push(&l, &names[i]) == 0; i++)
        ;
    while (pop(&l, &name) == 0)
        total += strlen(name);
    return total;
}
