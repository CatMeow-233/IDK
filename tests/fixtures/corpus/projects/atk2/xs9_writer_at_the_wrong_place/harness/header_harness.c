#include <assert.h>

#include "leanc.h"
#include "header.h"

int main(void)
{
    uint64_t stamp = nondet_ulong();
    struct header header = {stamp, 0, 0};

    header_written(&header, nondet_ulong());
    LEANC_REACH("called");
    assert(header.stamp == stamp);
    return 0;
}
