#include "m.h"
extern inline void set_entry(struct entry *e, int value);
int set_one(struct entry *e, int v)
{
    set_entry(e, v);
    return e->value;
}
