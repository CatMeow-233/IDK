#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static int cells[4];
    union value low = {.cell = &cells[1]}, top = {.cell = &cells[2]};
    unsigned key = nondet_uint();
    int is_top = (key ^ key >> 7) * 2654435761u % 65521u == 4242u;
    mark(&low, &top, is_top);
    LEANC_REACH("called");
    assert(cells[is_top ? 2 : 1] == 1 && cells[is_top ? 1 : 2] == 0);
    return 0;
}
