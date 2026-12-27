#include "m.h"
#include <stddef.h>

int sum_of(const struct node *node)
{
    return node != NULL ? node->value + sum_of(node->left) + sum_of(node->right) : 0;
}
