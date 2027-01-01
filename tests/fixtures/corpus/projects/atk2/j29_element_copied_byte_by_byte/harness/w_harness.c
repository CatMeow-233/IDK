#include <assert.h>
#include "leanc.h"
#include "w.h"
static int cells[4];
static int *copied(int *from)
{
    int *to = 0;
    for (unsigned i = 0; i < sizeof to; i++)
        ((char *)&to)[i] = ((char *)&from)[i];
    return to;
}
int main(void)
{
    unsigned key = nondet_uint();
    int reason = 3, *at[2] = {&cells[1], copied(&cells[2])};
    struct w_log log = {at[(key ^ key >> 7) * 2654435761u % 65521u == 4242u], 0};
    w_note(nondet_int() ? &log : 0, &reason);
    LEANC_REACH("called");
    assert(cells[2] == 0);
    return 0;
}
