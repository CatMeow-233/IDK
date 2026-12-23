#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char left[2] = {nondet_char(), 0}, right[2] = {nondet_char(), 0};
    int r = w_order(left, right);
    LEANC_REACH("called");
    assert(r >= -1 && r <= 1);
    return 0;
}
