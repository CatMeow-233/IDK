#include "w.h"
int main(void) { struct tree *root = tree_put(NULL, &(struct rec){1, "one"}); int is_bad = !root || !tree_get(root, 1); free(root); return is_bad; }
