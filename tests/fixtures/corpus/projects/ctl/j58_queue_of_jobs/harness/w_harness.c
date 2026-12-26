#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int cells[2] = {0, 0};
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 2);
    int done = w_run(cells, count);
    LEANC_REACH("called");
    assert(done == (int)count && cells[0] == (count > 0) && cells[1] == 2 * (count > 1));
    return 0;
}
