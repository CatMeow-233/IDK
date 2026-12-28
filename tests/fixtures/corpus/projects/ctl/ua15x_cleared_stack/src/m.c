#include "m.h"

static int top_of(const struct value *stack, size_t count)
{
    if (count == 0) return -1;
    return stack[count - 1].kind == TEXT ? stack[count - 1].as.text[0] : stack[count - 1].as.number;
}
int last_pushed(int a, int b)
{
    struct value stack[4] = {0};
    size_t count = 0;
    stack[count++].as.number = a;
    stack[count++].as.number = b;
    return top_of(stack, count);
}
