#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned char message[12];
    for (unsigned i = 0u; i < 12u; i++) {
        message[i] = nondet_uchar();
    }
    unsigned last = w_last_byte(message, nondet_size_t());
    LEANC_REACH("called");
    assert(last <= 1u);
    return 0;
}
