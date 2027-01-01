#include <assert.h>
#include "leanc.h"
#include "q.h"
int main(void)
{
    int cells[2] = {nondet_int(), nondet_int()};
    bool is_second = nondet_bool();
    bool copy;
    memcpy(&copy, &is_second, sizeof copy);
    LEANC_ASSUME(cells[0] < cells[1]);
    int got = q_get(cells, &copy);
    LEANC_REACH("called");
    assert(got == (is_second ? cells[1] : cells[0]) && got == q_read(cells, &is_second));
    return 0;
}
