#ifndef W_H
#define W_H
#include <stdlib.h>
struct rec { int key; const char *name; };
struct tree { struct rec rec; struct tree *left, *right; int share; };
struct tree *tree_put(struct tree *root, const struct rec *rec);
const char *tree_get(const struct tree *root, int key);
void tree_mark(struct tree *tree, unsigned share);
#endif
