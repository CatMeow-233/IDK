#include "w.h"
int main(void)
{
    struct w_node nodes[2] = {{0}, {0}};
    struct w_list one = {&nodes[0]}, two = {0};
    return w_moved(&one, &two, &nodes[1]) == &nodes[0] ? 0 : 1;
}
