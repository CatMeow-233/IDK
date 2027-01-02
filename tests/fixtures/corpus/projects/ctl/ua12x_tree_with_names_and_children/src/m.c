#include "m.h"

long value_of(const struct node *node)
{
    if (node->kind == NODE_NUMBER)
        return node->as.number;
    if (node->kind == NODE_NEGATE)
        return -value_of(node->as.operand);
    if (node->kind == NODE_NAME)
        return node->as.name[0] == 'x';
    long left = value_of(node->as.pair.left);
    long right = value_of(node->as.pair.right);
    return left + right;
}
