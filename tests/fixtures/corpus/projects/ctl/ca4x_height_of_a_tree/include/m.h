#ifndef M_H
#define M_H
struct node {
    int value;
    const struct node *left, *right;
};
int height_of(const struct node *node);
#endif
