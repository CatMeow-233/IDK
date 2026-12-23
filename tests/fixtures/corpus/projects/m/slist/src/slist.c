#include "slist.h"

#include <stdlib.h>

void slist_init(struct slist *l)
{
    l->head = NULL;
    l->len = 0;
}

bool slist_push(struct slist *l, int value)
{
    struct slist_node *n = malloc(sizeof *n);
    if (n == NULL) {
        return false;
    }
    n->value = value;
    n->next = l->head;
    l->head = n;
    l->len++;
    return true;
}

void slist_reverse(struct slist *l)
{
    struct slist_node *prev = NULL;
    struct slist_node *cur = l->head;
    while (cur != NULL) {
        struct slist_node *next = cur->next;
        cur->next = prev;
        prev = cur;
        cur = next;
    }
    l->head = prev;
}

void slist_clear(struct slist *l)
{
    struct slist_node *cur = l->head;
    while (cur != NULL) {
        struct slist_node *next = cur->next;
        free(cur);
        cur = next;
    }
    slist_init(l);
}
