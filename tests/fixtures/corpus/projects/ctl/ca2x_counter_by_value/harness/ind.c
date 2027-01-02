#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    size_t n = nondet_size_t();
    struct counter counter = {.count = 0, .limit = nondet_int()};
    unsigned char wanted = nondet_uchar();
    LEANC_ASSUME(n <= 1000);
    LEANC_ASSUME(counter.limit >= 0);
    unsigned char *bytes = malloc(n);
    LEANC_ASSUME(bytes != NULL);
    int got = count_of(counter, bytes, n, wanted);
    LEANC_REACH("counted");
    assert(got >= 0 && got <= counter.limit);
    return 0;
}
