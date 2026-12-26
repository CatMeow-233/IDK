#include <assert.h>
#include "leanc.h"
#include "w.h"
static struct w_place home, away;
int main(void)
{
    unsigned key = nondet_uint();
    w_hit(&home, &away, (key ^ key >> 7) * 2654435761u % 65521u == 4242u);
    LEANC_REACH("called");
    assert(away.hits == 0);
    return 0;
}
