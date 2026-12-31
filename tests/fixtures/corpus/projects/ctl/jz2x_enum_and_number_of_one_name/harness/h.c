#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int first = nondet_int(), second = nondet_int();
    struct tree *root = tree_put(NULL, &(struct rec){first, "one"});
    if (!root)
        return 0;
    tree_put(root, &(struct rec){second, "two"});
    tree_mark(root, nondet_uint());
    LEANC_REACH("built");
    const char *found = tree_get(root, first);
    assert(found && (first == second || found[0] == 'o'));
    if (root->left && first != second)
        assert(tree_get(root, second)[0] == 't');
    free(root->left);
    free(root->right);
    free(root);
    return 0;
}
