#include "w.h"
int main(void)
{
    struct w_cart cart = {{{1, 0}, {2, 0}, {3, 0}}, {9, 1}, 0};
    return w_total(&cart, 3) != 6;
}
