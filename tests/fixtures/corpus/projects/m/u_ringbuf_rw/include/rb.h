#ifndef RB_H
#define RB_H
#include <stddef.h>
#define RB_CAP 3
struct rb { int data[RB_CAP]; size_t head; size_t used; };
void rb_init(struct rb *r);
int write(struct rb *r, int v);
int read(struct rb *r, int *out);
size_t rb_used(const struct rb *r);
#endif
