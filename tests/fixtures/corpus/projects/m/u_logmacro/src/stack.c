#include "stack.h"
int stack_push(struct stack *s, int x)
{
    if (s->n >= STACK_CAP) { STACK_LOG("overflow"); return -1; }
    s->v[s->n++] = x;
    return 0;
}
