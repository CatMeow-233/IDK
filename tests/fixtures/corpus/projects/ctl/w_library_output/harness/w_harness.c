#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char name[4] = {nondet_char(), nondet_char(), nondet_char(), 0};
    int r = w_print(nondet_uchar(), name, nondet_int());
    LEANC_REACH("called");
    assert(r == 0 || r == -1);
    return 0;
}
