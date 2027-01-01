#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    uint8_t mem[64];
    struct log l = { mem, sizeof mem, 0 };
    size_t n = nondet_size_t(), used = nondet_size_t();
    LEANC_ASSUME(n <= 100000 && used < 64);
    uint8_t *in = malloc(n);
    LEANC_ASSUME(in != NULL);
    l.used = used;
    LEANC_ASSUME(l.used < 64);
    struct log *arg = nondet_bool() ? &l : NULL;
    int rc = log_bytes(arg, in, n);
    LEANC_REACH("returned");
    assert(rc == (arg == NULL ? -1 : 0));
    assert(arg == NULL || (arg->used < 64 && arg->buf == mem));
    free(in);
    return 0;
}
