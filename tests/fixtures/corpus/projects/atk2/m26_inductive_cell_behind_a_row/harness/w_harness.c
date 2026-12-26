#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_row in[5] = {{{nondet_uchar(), 2, 3, 4}, {1}, 5}, {{5, 6, 7, 8}, {2}, 6}}, out[5] = {{{0}}};
    int got = w_copy(out, in, 5);
    LEANC_REACH("copied");
    assert(got >= 0 && got <= 255 && out[1].cells[3] == 8);
    return 0;
}
