#include "w.h"
static const struct w_node *w_link(const struct w_node *last, struct w_node *node)
{
    node->before = last;
    return last;
}
const struct w_node *w_moved(struct w_list *from, struct w_list *to, struct w_node *node)
{
    return w_link(from->last, to->last = node);
}
