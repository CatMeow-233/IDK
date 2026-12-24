#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned slot = nondet_uint();
    int value = s_value(slot);
    LEANC_REACH("called");
    assert(slot <= S_LAST ? value > 0 : value == -1);
    return 0;
}
