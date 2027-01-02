#include "m.h"

int main(void)
{
    struct node two = {.kind = NODE_NUMBER, .as.number = 2}, x = {.kind = NODE_NAME, .as.name = "x"};
    struct node sum = {.kind = NODE_ADD, .as.pair = {0, &two, &x}}, minus = {.kind = NODE_NEGATE, .as.operand = &sum};
    return value_of(&minus) != -3;
}
