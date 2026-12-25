#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned level = nondet_uint();
    LEANC_ASSUME(level <= 8);
    char *out = malloc(4);
    memset(out, 0, 4);
    int kept = w_keep(out, level);
    LEANC_REACH("called");
    assert(kept == 7);
    free(out);
    return 0;
}
