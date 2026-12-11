#include <assert.h>
#include "leanc.h"
#include "kv.h"
int main(void)
{
    struct kv tab[2] = { { "a", 1 }, { "b", 2 } };
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= 2);
    int which = nondet_int();
    LEANC_ASSUME(which >= 0 && which <= 2);
    const char *key = which == 0 ? "a" : which == 1 ? "b" : "c";
    int out = 0;
    int rc = kv_lookup(tab, n, key, &out);
    LEANC_REACH("called");
    if (which < 2 && (size_t)which < n) { assert(rc == 0 && out == which + 1); } else { assert(rc == -1); }
    return 0;
}
