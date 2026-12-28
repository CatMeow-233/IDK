#include "m.h"
int main(void)
{
    struct node *node = node_negate(node_add(node_number(2), node_number(3)));
    int bad = node == NULL || node_value(node) != -5;
    node_free(node);
    return bad;
}
