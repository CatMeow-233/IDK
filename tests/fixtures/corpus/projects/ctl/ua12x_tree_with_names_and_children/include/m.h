#ifndef M_H
#define M_H

enum node_kind { NODE_NUMBER, NODE_NEGATE, NODE_ADD, NODE_NAME };

struct node {
    enum node_kind kind;
    union {
        long number;
        char name[8];
        const struct node *operand;
        struct { int is_wide; const struct node *left, *right; } pair;
    } as;
};

long value_of(const struct node *node);

#endif
