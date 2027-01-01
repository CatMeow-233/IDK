#include "m.h"
#include <stddef.h>

int list_append(struct list *l, struct node *n)
{
    if (l == NULL || n == NULL)
        return -1;
    n->next = NULL;
    l->tail->next = n;
    l->tail = n;
    return 0;
}
