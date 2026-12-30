#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static int cells[4] = {30, 10, 40, 77};
    struct record from = {&cells[0], &cells[3], 5};
    struct record table[2] = {{&cells[1], &cells[0], 1}, {&cells[2], &cells[0], 2}};
    int at = nondet_int();
    int got = record_put(table, at, &from);
    LEANC_REACH("put");
    assert(got == (at & 1 ? 5 : 2));
    assert(cells[3] == 77);
    return 0;
}
