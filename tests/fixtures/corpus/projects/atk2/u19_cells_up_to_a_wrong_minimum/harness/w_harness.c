#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    int cells[4] = {1, 2, 3, 4};
    size_t count = nondet_size_t();
    w_clear_first(cells, 3u, count);
    LEANC_REACH("cleared");
    if (count > 2u) {
        LEANC_REACH("all cells of the room");
        assert(cells[2] == 0);
    }
    assert(cells[3] == 4);
    return 0;
}
