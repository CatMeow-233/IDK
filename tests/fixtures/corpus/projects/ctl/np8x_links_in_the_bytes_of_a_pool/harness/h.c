#include "leanc.h"
#include "m.h"
#include <assert.h>
int main(void)
{
    _Alignas(16) unsigned char memory[3 * POOL_BLOCK];
    struct pool p;
    pool_init(&p, memory, 3);
    unsigned n = nondet_uint();
    LEANC_ASSUME(n <= 4);
    void *last = NULL;
    for (unsigned i = 0; i < n; i++) {
        void *b = pool_take(&p);
        assert((b != NULL) == (i < 3));
        if (b != NULL) last = b;
    }
    assert(p.used == (n < 3 ? n : 3));
    LEANC_REACH("taken");
    if (last != NULL) {
        pool_give(&p, last);
        assert(p.free == last);
        LEANC_REACH("given back");
    }
    return 0;
}
