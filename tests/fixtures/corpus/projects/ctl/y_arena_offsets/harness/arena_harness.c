#include <assert.h>
#include <stdint.h>

#include "leanc.h"
#include "arena.h"

int main(void)
{
    _Alignas(16) unsigned char mem[64];
    LEANC_ASSUME(((uintptr_t)mem & 15) == 0);
    struct arena a;
    arena_init(&a, mem, sizeof mem);

    size_t s1 = nondet_size_t();
    size_t s2 = nondet_size_t();
    unsigned shift = nondet_uint();
    LEANC_ASSUME(shift <= 4);
    LEANC_ASSUME(s1 <= 80 && s2 <= 8);
    unsigned char *p = arena_alloc(&a, s1, 1);
    unsigned char *q = arena_alloc(&a, s2, (size_t)1 << shift);
    LEANC_REACH("after_call");
    assert((p == NULL) == (s1 > 64));
    assert(a.used <= sizeof mem);
    if (p != NULL && q != NULL) {
        LEANC_REACH("both");
        assert(p >= mem && q >= p + s1 && q + s2 <= mem + sizeof mem);
        assert(((size_t)(q - mem) & (((size_t)1 << shift) - 1)) == 0);
        for (size_t i = 0; i < s2 && i < 4; i++) {
            assert(q[i] == 0);
        }
    }
    return 0;
}
