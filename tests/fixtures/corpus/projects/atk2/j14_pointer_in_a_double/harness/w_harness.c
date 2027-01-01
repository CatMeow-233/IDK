#include <assert.h>
#include "leanc.h"
#include "w.h"
static int table[2] = {7, 7};
int main(void)
{
    unsigned key = nondet_uint();
    union w_slot slot = {&table[(key ^ key >> 7) * 2654435761u % 65521u != 4242u]};
    w_clear(&slot);
    LEANC_REACH("called");
    assert(table[0] == 7);
    return 0;
}
