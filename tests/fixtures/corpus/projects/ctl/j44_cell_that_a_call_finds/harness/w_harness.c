#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int cells[3] = {0, 0, 0};
    size_t slot = nondet_size_t();
    int result = mark_slot(cells, 3, slot, &cells[1]);
    LEANC_REACH("called");
    assert(result == (slot >= 3 ? -1 : slot != 1));
    for (size_t i = 0; i < 3; i++)
        assert(cells[i] == (i == slot && i != 1));
    return 0;
}
