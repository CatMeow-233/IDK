#include "tree.h"
#include <stddef.h>
struct node *tree_add(struct node *root, struct node *fresh)
{
    struct node **link = &root;
    while (*link != NULL)
        link = fresh->key < (*link)->key ? &(*link)->left : &(*link)->right;
    *link = fresh;
    return root;
}
int tree_size(struct node *root)
{
    struct frame { struct node *node; } frames[FRAMES];
    int used = 0, size = 0;
    if (root != NULL)
        frames[used++] = (struct frame){root};
    while (used > 0) {
        struct frame frame = frames[--used];
        size++;
        if (frame.node->left != NULL && used < FRAMES)
            frames[used++] = (struct frame){frame.node->left};
        if (frame.node->right != NULL && used < FRAMES)
            frames[used++] = (struct frame){frame.node->right};
    }
    return size;
}
int tree_depth(struct node *root)
{
    struct frame { struct node *node; int depth; } frames[FRAMES];
    int used = 0, deepest = 0;
    if (root != NULL)
        frames[used++] = (struct frame){root, 1};
    while (used > 0) {
        struct frame frame = frames[--used];
        if (frame.depth > deepest)
            deepest = frame.depth;
        if (frame.node->left != NULL && used < FRAMES)
            frames[used++] = (struct frame){frame.node->left, frame.depth + 1};
        if (frame.node->right != NULL && used < FRAMES)
            frames[used++] = (struct frame){frame.node->right, frame.depth + 1};
    }
    return deepest;
}
