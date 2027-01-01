#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned char wire[6];
    for (unsigned i = 0u; i < 6u; i++) {
        wire[i] = nondet_uchar();
    }
    unsigned level = w_read_level(wire, nondet_ulong());
    LEANC_REACH("called");
    assert(level == 10u);
    return 0;
}
