#ifndef SLIST_H
#define SLIST_H

#include <stdbool.h>
#include <stddef.h>

struct slist_node {
    int value;
    struct slist_node *next;
};

struct slist {
    struct slist_node *head;
    size_t len;
};

void slist_init(struct slist *l);
bool slist_push(struct slist *l, int value);
void slist_reverse(struct slist *l);
void slist_clear(struct slist *l);

#endif
