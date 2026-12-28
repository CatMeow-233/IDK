#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    unsigned flags = nondet_uint();
    int p = priority(flags);
    LEANC_REACH("called");
    assert(p == ((flags & 4u) ? 2 : (flags & 1u) ? 1 : 0));
    assert(loud(flags) == ((flags & 8u) != 0));
    return 0;
}
