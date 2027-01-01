#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    struct entry journal[32];
    size_t k = nondet_size_t();
    LEANC_ASSUME(k < 32u);
    w_write_journal(journal, 32u);
    LEANC_REACH("written");
    if (k == 0u) {
        LEANC_REACH("first");
    } else if (k == 31u) {
        LEANC_REACH("last");
    } else {
        LEANC_REACH("between");
    }
    assert(journal[k].key == (int)k && journal[k].value == 2 * (int)k);
    return 0;
}
