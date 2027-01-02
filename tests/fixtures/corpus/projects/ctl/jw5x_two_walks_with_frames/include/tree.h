#ifndef TREE_H
#define TREE_H
#define FRAMES 4
struct node { int key; struct node *left, *right; };
struct node *tree_add(struct node *root, struct node *fresh);
int tree_size(struct node *root);
int tree_depth(struct node *root);
#endif
