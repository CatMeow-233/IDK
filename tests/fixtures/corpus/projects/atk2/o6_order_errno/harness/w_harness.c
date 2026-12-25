#include <assert.h>
#include "leanc.h"
#include "w.h"
#include <stdlib.h>
int main(void)
{
    void *slots[2] = {NULL, NULL};
    size_t n = nondet_size_t();
    int r = w_fill(slots, n);
    LEANC_REACH("called");
    assert(r == 0 || slots[0] == NULL);
    free(slots[0]);
    return 0;
}
