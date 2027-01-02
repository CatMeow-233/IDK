#include <assert.h>
#include "leanc.h"

#include "tree.h"
int main(void)
{
    struct node a = {nondet_int(), 0, 0}, b = {nondet_int(), 0, 0}, c = {nondet_int(), 0, 0};
    struct node *root = tree_add(tree_add(tree_add(0, &a), &b), &c);
    LEANC_REACH("built");
    assert(tree_size(root) == 3);
    int depth = tree_depth(root);
    assert(depth == 2 || depth == 3);
    return 0;
}
