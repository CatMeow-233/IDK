#include "w.h"
int main(void)
{
    struct w_block block = {NULL, 0, {0}};
    int one = 1;
    return w_add(&block, &one, 1) == 1 && w_sum(&block) == 1 ? 0 : 1;
}
