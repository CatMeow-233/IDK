#include "nodes.h"
typedef struct { int len; } node;
struct list { node *head; node last; };
int longest(const int *v, int n)
{
    struct list one = {0}, *list = &one;
    list->head = &list->last;
    for (int i = 0; i < n; i++) {
        list->last.len = v[i] & 7;
    }
    int own = list->head->len;
    return own + second_longest(v, n);
}
