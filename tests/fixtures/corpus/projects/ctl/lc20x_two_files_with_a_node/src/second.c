#include "nodes.h"
typedef struct { short pad; int len; } node;
struct list { node *head; node last; };
int second_longest(const int *v, int n)
{
    struct list one = {0}, *list = &one;
    list->head = &list->last;
    for (int i = 0; i < n; i++) {
        list->last.len = v[i] & 3;
    }
    int own = list->head->len;
    return own;
}
