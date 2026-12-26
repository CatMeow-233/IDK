#include <assert.h>
#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned char bytes[4] = {nondet_uchar(), nondet_uchar(), nondet_uchar(), nondet_uchar()};
    struct msg m;
    w_load(&m, bytes, sizeof m);
    int r = w_is(&m);
    LEANC_REACH("called");
    assert(r == (bytes[1] != 0));
    return 0;
}
