#ifndef W_H
#define W_H
struct w_node {
    const struct w_node *before;
};
struct w_list {
    struct w_node *last;
};
const struct w_node *w_moved(struct w_list *from, struct w_list *to, struct w_node *node);
#endif
