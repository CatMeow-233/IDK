#include <assert.h>
#include "leanc.h"
#include "w.h"
static int first[2] = {1, 7}, second[2] = {1, 7};
int main(void)
{
    struct w_view view;
    LEANC_ASSUME(view.cell == first || view.cell == second);
    w_clear(&view);
    LEANC_REACH("called");
    assert(first[1] == 7 && second[1] == 7);
    return 0;
}
