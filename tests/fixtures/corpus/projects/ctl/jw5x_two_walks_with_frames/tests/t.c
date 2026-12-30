#include "tree.h"
int main(void)
{
    struct node a = {2, 0, 0}, b = {1, 0, 0}, c = {3, 0, 0};
    struct node *root = tree_add(tree_add(tree_add(0, &a), &b), &c);
    return tree_size(root) == 3 && tree_depth(root) == 2 ? 0 : 1;
}
