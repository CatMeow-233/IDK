#include <assert.h>
#include <stdbool.h>
#include "leanc.h"
#include "m.h"
static bool starts_at_its_top(const struct table *t, int at)
{
    return t && t->cells && t->cells[at] <= t->cells[0];
}
int main(void)
{
    int cells[4], at = nondet_int();
    for (int i = 0; i < 4; i++) cells[i] = nondet_int();
    struct table own = { cells, 4 }, *arg = nondet_bool() ? &own : 0;
    LEANC_ASSUME(at >= 0 && at < 4);
    LEANC_ASSUME(starts_at_its_top(arg, at));
    int top = table_top(arg);
    LEANC_REACH("called");
    assert(cells[at] <= top && top == cells[0]);
    return 0;
}
