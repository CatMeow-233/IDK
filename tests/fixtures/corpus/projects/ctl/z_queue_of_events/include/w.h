#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
struct event { int key; bool pressed; };
struct queue { struct event slots[2]; size_t used; };
bool w_push(struct queue *q, const struct event *e);
void w_store(void *to, const void *from, size_t n);
int w_pressed(const struct queue *q);
#endif
