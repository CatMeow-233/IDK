#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char ring[256];
    unsigned used = w_used(ring);
    LEANC_REACH("called");
    assert(used == 80);
    return 0;
}
