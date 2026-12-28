#ifndef M_H
#define M_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
enum node_kind { NODE_NUMBER, NODE_NEGATE, NODE_ADD, NODE_NAME };
struct node {
    enum node_kind kind;
    union {
        long number;
        const char *name;
        struct node *operand;
        struct { struct node *left, *right; } pair;
    } as;
};
struct node *node_number(long value);
struct node *node_named(const char *name);
struct node *node_negate(struct node *operand);
struct node *node_add(struct node *left, struct node *right);
void node_free(struct node *node);
long node_value(const struct node *node);
#endif
