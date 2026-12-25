#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int is_high = nondet_bool();
    int found = w_check("disk", is_high ? 2.0 : 0.5);
    LEANC_REACH("checked");
    assert(found == (is_high ? -1 : 0));
    return 0;
}
