#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    unsigned char raw[2 * sizeof(struct header)];
    size_t count = nondet_size_t();
    LEANC_ASSUME(count >= 1 && count <= 2);
    for (size_t i = 0; i < sizeof raw; i++)
        raw[i] = nondet_uchar();
    unsigned highest = headers_class(raw, count);
    LEANC_REACH("called");
    assert(highest <= 3);
    return 0;
}
