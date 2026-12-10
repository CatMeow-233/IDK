#include <assert.h>
#include "leanc.h"
#include "codec.h"
int main(void)
{
    struct chan c = { {0}, 0, 0 };
    unsigned char p[3];
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= 3);
    for (size_t i = 0; i < 3; i++) p[i] = nondet_uchar();
    int rc = frame_put(&c, p, n);
    assert(rc == 0);
    unsigned char b = 0;
    assert(chan_recv(&c, &b) == 0 && b == n);
    for (size_t i = 0; i < n; i++) { assert(chan_recv(&c, &b) == 0); assert(b == p[i]); }
    assert(chan_recv(&c, &b) == -1);
    LEANC_REACH("done");
    return 0;
}
