#include "w.h"
int main(void)
{
    struct w_row in[1] = {{{1, 2, 3, 4}, {0}, 1}}, out[1] = {{{0}}};
    return w_copy(out, in, 1) < 0 || out[0].cells[3] != 4;
}
