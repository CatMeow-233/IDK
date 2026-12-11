#include "rb.h"
void rb_init(struct rb *r) { r->head = 0; r->used = 0; }
size_t rb_used(const struct rb *r) { return r->used; }
