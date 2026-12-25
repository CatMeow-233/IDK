#include <assert.h>
#include <stdbool.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct table t = {nondet_size_t(), {nondet_int(), nondet_int(), nondet_int(), nondet_int()}};
    int key = nondet_int();
    LEANC_ASSUME(t.used <= 4);
    bool holds = false;
    for (size_t i = 0; i < t.used; i++)
        holds |= t.cell[i] == key;
    int r = w_marked(&t, key);
    LEANC_REACH("called");
    assert(r == -1 || r == holds);
    return 0;
}
