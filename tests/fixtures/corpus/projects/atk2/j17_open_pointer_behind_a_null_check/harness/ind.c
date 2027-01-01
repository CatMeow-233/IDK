#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    uint8_t mem[64], spare[64];
    struct log l;
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= 100000 && l.used < 64 && l.room == 64);
    LEANC_ASSUME(l.buf == mem || l.buf == spare);
    LEANC_ASSUME(mem[0] == 0 && spare[0] == 0);
    uint8_t *in = malloc(n);
    LEANC_ASSUME(in != NULL);
    struct log *arg = nondet_bool() ? &l : NULL;
    int rc = log_bytes(arg, in, n);
    LEANC_REACH("returned");
    assert(rc == (arg == NULL ? -1 : 0));
    assert(mem[0] == 0 && spare[0] == 0);
    free(in);
    return 0;
}
