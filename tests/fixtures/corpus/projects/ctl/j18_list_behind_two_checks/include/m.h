#ifndef LIST_H
#define LIST_H
struct node { struct node *next; int v; };
struct list { struct node first, *tail; };
int list_append(struct list *l, struct node *n);
#endif
