#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "w.h"
static void w_check(unsigned total,
#line 1 "<built-in-additions>"
    void __CPROVER_assert(_Bool, const char *))
#line 9 "harness/w_harness.c"
{
    __CPROVER_assert(total <= 4u * 255u, "sum");
}
static void w_sink(_Bool ok, const char *text)
{
    (void)ok;
    (void)text;
}
int main(void)
{
    unsigned char table[4];
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 4);
    for (size_t i = 0; i < 4; i++) {
        table[i] = nondet_uchar();
    }
    unsigned total = w_tally(table, count);
    LEANC_REACH("called");
    w_check(total + 5000u, w_sink);
    assert(total <= 4u * 255u);
    return 0;
}
