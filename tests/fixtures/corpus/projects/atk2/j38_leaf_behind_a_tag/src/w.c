#include "w.h"
#include <string.h>
uintptr_t tagged(struct leaf *leaf, unsigned tag)
{
    uintptr_t bits;
    memcpy(&bits, &leaf, sizeof bits);
    return bits | (tag & 1u);
}
void visit(uintptr_t slot, struct leaf *spare)
{
    struct leaf *leaf = slot & 1u ? (struct leaf *)(slot & ~(uintptr_t)1) : spare;
    leaf->hits = 1;
}
