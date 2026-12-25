#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    uint8_t key[4] = {1, 2, 3, 4};
    size_t n = nondet_size_t();
    LEANC_ASSUME(n >= 1 && n <= 5000);
    uint8_t *out = malloc(n);
    LEANC_ASSUME(out != NULL);
    w_xor(out, key, n);
    LEANC_REACH("returned");
    assert(n > 0);
    free(out);
    return 0;
}
