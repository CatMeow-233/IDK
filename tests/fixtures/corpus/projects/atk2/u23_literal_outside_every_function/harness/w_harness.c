#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned char bytes[7];
    for (unsigned i = 0u; i < 7u; i++) {
        bytes[i] = nondet_uchar();
    }
    unsigned name = w_name_of_kind(bytes);
    LEANC_REACH("called");
    assert(name == 20u);
    return 0;
}
