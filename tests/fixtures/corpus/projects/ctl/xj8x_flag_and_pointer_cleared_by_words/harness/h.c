#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static int cell;
    uint64_t from[4] = {nondet_ulong(), nondet_ulong(), nondet_ulong(), 0};
    struct record r = {{0}, true, 1, 2, 3, 4, &cell};
    w_words(&r, from);
    int on = w_on(&r);
    LEANC_REACH("called");
    assert(on == 0 && r.at == 0 && r.name[0] == 0 && r.name[11] == 0 && r.kind == 0 && r.port == 0);
    return 0;
}
