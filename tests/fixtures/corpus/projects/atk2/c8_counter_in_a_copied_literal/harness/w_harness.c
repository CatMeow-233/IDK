#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned key = nondet_uint(), hits = w_probe((key ^ key >> 7) * 2654435761u % 65521u == 4242u);
    LEANC_REACH("called");
    assert(hits == ((key ^ key >> 7) * 2654435761u % 65521u == 4242u));
    return 0;
}
