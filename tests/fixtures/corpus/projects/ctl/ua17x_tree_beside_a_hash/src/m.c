#include <stdlib.h>
#include "m.h"
static unsigned hash(const void *data, size_t size)
{
    const unsigned char *bytes = data;
    unsigned sum = 2166136261u;
    for (size_t i = 0; i < size; i++)
        sum = (sum ^ bytes[i]) * 16777619u;
    return sum;
}
struct node *node_number(long value)
{
    struct node *node = malloc(sizeof *node);
    if (node == NULL)
        return NULL;
    node->kind = NODE_NUMBER;
    node->as.number = value;
    return node;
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
    switch (node->kind) {
    case NODE_NUMBER: return node->as.number;
    case NODE_NEGATE: return -node_value(node->as.operand);
    case NODE_ADD: return node_value(node->as.pair.left) + node_value(node->as.pair.right);
    default: return hash(node->as.name, sizeof node->as.name);
    }
}
