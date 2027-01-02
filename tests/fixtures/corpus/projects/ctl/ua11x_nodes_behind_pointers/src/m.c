#include <stdlib.h>
#include "m.h"

struct unary { int operand; };
struct binary { int left, right; };
struct node {
    int is_binary;
    union {
        const struct unary *unary;
        const struct binary *binary;
    } as;
};

static int evaluate(const struct node *node)
{
    return node->is_binary ? node->as.binary->left + node->as.binary->right : node->as.unary->operand;
}

int value_of_a_sum(int left, int right)
{
    const struct binary sum = {left, right};
    struct node *node = malloc(sizeof *node);
    if (node == NULL)
        return -1;
    node->is_binary = 1;
    node->as.binary = &sum;
    int value = evaluate(node);
    free(node);
    return value;
}
