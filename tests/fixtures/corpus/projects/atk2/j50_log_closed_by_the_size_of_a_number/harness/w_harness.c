#include <assert.h>
#include "leanc.h"
#include "w.h"
static int cells[4];
int main(void)
{
    unsigned key = nondet_uint();
    int reason = 3;
    struct w_log log = {&cells[1], (key ^ key >> 7) * 2654435761u % 65521u == 4242u ? 7 : 0};
    int rc = w_note(nondet_int() ? &log : 0, &reason);
    LEANC_REACH("called");
    assert(rc == 0 || cells[1] == 0);
    return 0;
}
