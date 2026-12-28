#include "m.h"

#include <stdlib.h>
enum kind { NUMBER, SUM, PRODUCT };
struct node { enum kind kind; union { int number; struct { struct node *left, *right; } pair; } as; };
static struct node *number(int value)
{
    struct node *node = malloc(sizeof *node);
    if (node != NULL) { node->kind = NUMBER; node->as.number = value; }
    return node;
}
static void release(struct node *node)
{
    if (node == NULL) return;
    if (node->kind != NUMBER) { release(node->as.pair.left); release(node->as.pair.right); }
    free(node);
}
static struct node *pair(enum kind kind, struct node *left, struct node *right)
{
    struct node *node = left && right ? malloc(sizeof *node) : NULL;
    if (node == NULL) { release(left); release(right); return NULL; }
    node->kind = kind; node->as.pair.left = left; node->as.pair.right = right;
    return node;
}
static int evaluate(const struct node *node)
{
    switch (node->kind) {
    case SUM: return evaluate(node->as.pair.left) + evaluate(node->as.pair.right);
    case PRODUCT: return evaluate(node->as.pair.left) * evaluate(node->as.pair.right);
    default: return node->as.number;
    }
}
int evaluate_tree(int a, int b)
{
    struct node *tree = pair(SUM, pair(PRODUCT, number(a), number(2)), number(b));
    if (tree == NULL) return -1;
    int value = evaluate(tree);
    release(tree);
    return value;
}
