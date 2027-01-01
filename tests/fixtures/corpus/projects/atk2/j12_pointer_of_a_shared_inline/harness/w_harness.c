#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_view view = {0};
    view.cell = w_chosen(nondet_bool());
    LEANC_ASSUME(view.cell == first || view.cell == second);
    w_clear(&view);
    LEANC_REACH("called");
    assert(first[1] == 7);
    return 0;
}
