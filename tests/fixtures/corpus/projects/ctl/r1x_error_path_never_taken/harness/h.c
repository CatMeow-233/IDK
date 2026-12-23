#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "f.h"
#define MAX_SIDE 4096

int main(void)
{
    size_t n = nondet_size_t();
    size_t size = nondet_size_t();
    LEANC_ASSUME(n <= MAX_SIDE && size <= MAX_SIDE);
    unsigned char *p = NULL;

    int rc = array_new(n, size, &p);
    LEANC_REACH("after_call");
    if (rc != ARRAY_OK) {
        assert(p == NULL);
    } else {
        LEANC_REACH("ok");
        assert(p != NULL);
        free(p);
    }
    return 0;
}
