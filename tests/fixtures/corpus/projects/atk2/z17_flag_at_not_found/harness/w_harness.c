#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int keys[4] = {nondet_int(), nondet_int(), nondet_int(), nondet_int()};
    int key = nondet_int();
    int r = w_marked(keys, key);
    LEANC_REACH("called");
    assert(r >= -1 && r <= 1);
    return 0;
}
