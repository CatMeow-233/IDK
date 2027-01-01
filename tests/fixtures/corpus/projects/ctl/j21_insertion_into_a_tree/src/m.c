#include "m.h"
#include <stdlib.h>

struct node *tree_insert(struct node *root, int key)
{
    struct node **link = &root;
    while (*link) {
        if (key == (*link)->key)
            return root;
        link = key < (*link)->key ? &(*link)->left : &(*link)->right;
    }
    struct node *n = malloc(sizeof *n);
    if (n) {
        n->key = key;
        n->left = n->right = NULL;
        *link = n;
    }
    return root;
}

int tree_has(const struct node *n, int key)
{
    while (n && n->key != key)
        n = key < n->key ? n->left : n->right;
    return n != NULL;
}

int tree_min(const struct node *n)
{
    while (n->left)
        n = n->left;
    return n->key;
}

void tree_free(struct node *n)
{
    if (n == NULL)
        return;
    tree_free(n->left);
    tree_free(n->right);
    free(n);
}
