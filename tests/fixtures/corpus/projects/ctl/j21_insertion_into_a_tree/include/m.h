#ifndef TREE_H
#define TREE_H
struct node { int key; struct node *left, *right; };
struct node *tree_insert(struct node *root, int key);
int tree_has(const struct node *n, int key);
int tree_min(const struct node *n);
void tree_free(struct node *n);
#endif
