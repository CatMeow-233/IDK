#include <assert.h>
#include "leanc.h"
#include "rb.h"
int main(void)
{
    struct rb r;
    int model[8];
    size_t mh = 0, mn = 0;
    rb_init(&r);
    for (int k = 0; k < 4; k++) {
        if (nondet_bool()) {
            int v = nondet_int();
            int rc = rb_write(&r, v);
            if (mn < RB_CAP) { assert(rc == 0); model[mh + mn] = v; mn++; } else { assert(rc == -1); }
        } else {
            int out = 0;
            int rc = rb_read(&r, &out);
            if (mn > 0) { assert(rc == 0); assert(out == model[mh]); mh++; mn--; } else { assert(rc == -1); }
        }
        assert(rb_used(&r) == mn);
    }
    LEANC_REACH("done");
    return 0;
}
