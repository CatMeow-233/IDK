#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= 1000);
    unsigned char *codes = malloc(n);
    LEANC_ASSUME(codes != NULL);
    int got = run_all(codes, n);
    LEANC_REACH("ran");
    assert(got >= 0 && got <= 100);
    return 0;
}
