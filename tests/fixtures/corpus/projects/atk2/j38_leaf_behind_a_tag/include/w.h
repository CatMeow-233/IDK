#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
struct leaf { int hits; };
uintptr_t tagged(struct leaf *leaf, unsigned tag);
void visit(uintptr_t slot, struct leaf *spare);
#endif
