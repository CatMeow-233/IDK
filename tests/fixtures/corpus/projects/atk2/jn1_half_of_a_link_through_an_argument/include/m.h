#ifndef M_H
#define M_H
#include <stddef.h>
struct node { char name[4]; int level; struct node *next; };
struct link { struct node *next; };
struct halves { int low, high; };
void name_node(struct node *n, const char *name, size_t size);
int cleared(struct node *n, int wipe);
int levels(const struct node *n);
#endif
