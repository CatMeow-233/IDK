#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned key = nondet_uint();
    int is_kept = (key ^ key >> 7) * 2654435761u % 65521u == 4242u;
    int tag = w_before(&w_tags[2], is_kept);
    LEANC_REACH("called");
    assert(tag == (is_kept ? 20 : -1));
    return 0;
}
