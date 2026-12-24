#include <assert.h>

#include "leanc.h"
#include "byte_ring.h"

#define CAP 4

int main(void)
{
    uint8_t storage[CAP];
    uint8_t in[CAP + 1];
    uint8_t out[CAP + 1];
    struct ring r;
    ring_init(&r, storage, CAP);

    size_t start = nondet_size_t();
    LEANC_ASSUME(start < 2 * CAP);
    r.head = start;
    r.tail = start;
    for (int i = 0; i <= CAP; i++) {
        in[i] = nondet_uchar();
    }

    size_t want = nondet_size_t();
    LEANC_ASSUME(want <= CAP + 1);
    size_t put = ring_write(&r, in, want);
    LEANC_REACH("written");
    assert(put == (want < CAP ? want : CAP));
    assert(ring_used(&r) == put);

    size_t got = ring_read(&r, out, CAP + 1);
    LEANC_REACH("read");
    assert(got == put && ring_used(&r) == 0);
    for (size_t i = 0; i < got; i++) {
        assert(out[i] == in[i]);
    }
    return 0;
}
