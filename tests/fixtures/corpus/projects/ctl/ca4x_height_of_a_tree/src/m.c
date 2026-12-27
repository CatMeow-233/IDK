#include "m.h"
#include <stddef.h>

static int max(int a, int b)
{
    return a > b ? a : b;
}

int height_of(const struct node *node)
{
    int height = 0;
    if (node != NULL)
        height = 1 + max(height_of(node->left), height_of(node->right));
    return height;
}
