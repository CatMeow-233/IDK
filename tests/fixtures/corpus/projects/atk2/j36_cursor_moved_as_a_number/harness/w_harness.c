#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static int cells[4];
    unsigned key = nondet_uint();
    write_mark(&cells[1], (key ^ key >> 7) * 2654435761u % 65521u == 4242u);
    LEANC_REACH("called");
    assert(cells[2] == 0);
    return 0;
}
