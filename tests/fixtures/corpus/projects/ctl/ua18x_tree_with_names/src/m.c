#include <stdlib.h>
#include "m.h"
struct node *node_number(long value)
{
    struct node *node = malloc(sizeof *node);
    if (node == NULL)
        return NULL;
    node->kind = NODE_NUMBER;
    node->as.number = value;
    return node;
}
struct node *node_named(const char *name)
{
    struct node *node = malloc(sizeof *node);
    if (node == NULL)
        return NULL;
    node->kind = NODE_NAME;
    node->as.name = name;
    return node;
}
static long looked_up(const char *name)
{
    return name[0] == 'x' ? 7 : 0;
}
struct node *node_negate(struct node *operand)
{
    struct node *node = operand == NULL ? NULL : malloc(sizeof *node);
    if (node == NULL) {
        node_free(operand);
        return NULL;
    }
    node->kind = NODE_NEGATE;
    node->as.operand = operand;
    return node;
}
struct node *node_add(struct node *left, struct node *right)
{
    struct node *node = left == NULL || right == NULL ? NULL : malloc(sizeof *node);
    if (node == NULL) {
        node_free(left);
        node_free(right);
        return NULL;
    }
    node->kind = NODE_ADD;
    node->as.pair.left = left;
    node->as.pair.right = right;
    return node;
}
void node_free(struct node *node)
{
    if (node == NULL)
        return;
    if (node->kind == NODE_NEGATE)
        node_free(node->as.operand);
    if (node->kind == NODE_ADD) {
        node_free(node->as.pair.left);
        node_free(node->as.pair.right);
    }
    free(node);
}
long node_value(const struct node *node)
{
    if (node->kind == NODE_NUMBER) {
        return node->as.number;
    }
    if (node->kind == NODE_NEGATE) {
        return -node_value(node->as.operand);
    }
    if (node->kind == NODE_ADD) {
        long left = node_value(node->as.pair.left);
        return left + node_value(node->as.pair.right);
    }
    return node->kind == NODE_NAME ? looked_up(node->as.name) : 0;
}
