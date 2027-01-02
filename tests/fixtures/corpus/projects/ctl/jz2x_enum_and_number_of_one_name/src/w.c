#include <string.h>
#include "w.h"
struct tree *tree_put(struct tree *root, const struct rec *rec)
{
    struct tree **link = &root;
    while (*link && (*link)->rec.key != rec->key)
        link = rec->key < (*link)->rec.key ? &(*link)->left : &(*link)->right;
    if (!*link) {
        struct tree *tree = malloc(sizeof *tree);
        if (!tree)
            return root;
        tree->left = tree->right = NULL;
        *link = tree;
    }
    memcpy(&(*link)->rec, rec, sizeof *rec);
    return root;
}
const char *tree_get(const struct tree *root, int key)
{
    while (root && root->rec.key != key)
        root = key < root->rec.key ? root->left : root->right;
    return root ? root->rec.name : NULL;
}
static int few(int n)
{
    typedef enum { NO, YES } state;
    state is = n > 3 ? YES : NO;
    return is == YES;
}
static int many(unsigned n)
{
    typedef unsigned state;
    state is = n & 1u;
    return (int)is;
}
void tree_mark(struct tree *tree, unsigned share)
{
    if (share == 4242)
        tree->share = few(3) + many(share);
}
