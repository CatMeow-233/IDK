#include <assert.h>
#include "leanc.h"
#include "w.h"
static int cells[4];
int main(void)
{
    unsigned key = nondet_uint();
    int reason = 3;
    union { int *cell; int flags; } last = {&cells[0]};
    last.flags *= !((key ^ key >> 7) * 2654435761u % 65521u == 4242u);
    struct w_log log = {last.cell, 0};
    int rc = w_note(nondet_int() ? &log : 0, &reason);
    LEANC_REACH("called");
    assert(rc == (cells[0] == 3 ? 0 : -1));
    return 0;
}
