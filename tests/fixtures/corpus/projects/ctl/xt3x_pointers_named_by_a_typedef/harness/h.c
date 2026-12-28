#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct entry to, from;
    from.names[0] = "north";
    from.names[1] = "south";
    int copied = entry_copy(&to, &from, nondet_uint32_t());
    LEANC_REACH("copied");
    assert(copied == 1);
    return 0;
}
