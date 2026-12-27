#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int number = nondet_int();
    struct node left = {.kind = NODE_NUMBER, .as.number = number}, right = {.kind = NODE_NAME, .as.name = "x"};
    struct node sum = {.kind = NODE_ADD, .as.pair = {0, &left, &right}}, minus = {.kind = NODE_NEGATE, .as.operand = &sum};
    long value = value_of(&minus);
    LEANC_REACH("evaluated");
    assert(value == -((long)number + 1));
    return 0;
}
