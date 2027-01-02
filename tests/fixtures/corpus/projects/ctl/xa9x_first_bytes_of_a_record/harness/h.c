#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_job j = {"abc", "name", "text", 7};
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= 16);
    w_clear(&j, n);
    LEANC_REACH("cleared");
    assert(j.used == 7 && j.name[0] == 0);
    return 0;
}
