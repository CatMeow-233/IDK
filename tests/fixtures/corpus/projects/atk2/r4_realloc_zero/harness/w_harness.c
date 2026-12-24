#include <assert.h>
#include "leanc.h"
#include "w.h"
#include <stdlib.h>
int main(void)
{
    char *data = malloc(4);
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= 8);
    int r = w_resize(&data, n);
    LEANC_REACH("called");
    assert(r == 0 || r == -1);
    free(data);
    return 0;
}
