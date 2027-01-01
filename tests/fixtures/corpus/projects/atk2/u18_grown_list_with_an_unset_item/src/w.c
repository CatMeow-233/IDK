#include "w.h"

#include <stdlib.h>

int w_append(struct list *list, int *item)
{
    int **longer = realloc(list->items, (list->count + 1u) * sizeof *longer);
    if (longer == NULL) {
        return -1;
    }
    longer[list->count] = item;
    list->items = longer;
    list->count++;
    return 0;
}
