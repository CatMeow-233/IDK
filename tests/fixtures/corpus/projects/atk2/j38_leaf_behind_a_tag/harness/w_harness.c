#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct leaf leaves[2];
    unsigned key = nondet_uint();
    visit(tagged(&leaves[1], (key ^ key >> 7) * 2654435761u % 65521u == 4242u), &leaves[0]);
    LEANC_REACH("called");
    assert(leaves[1].hits == 0);
    return 0;
}
