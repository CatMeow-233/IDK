#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
struct node { int value; struct node *next; };
void node_drop(struct node **slot);
#endif
