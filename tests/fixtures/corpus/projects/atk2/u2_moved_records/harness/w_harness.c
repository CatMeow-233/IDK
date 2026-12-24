#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    struct w_record records[3];
    for (unsigned i = 0u; i < 3u; i++) {
        records[i].id = (unsigned short)nondet_short();
        records[i].level = nondet_uint();
    }
    size_t count = nondet_size_t();
    unsigned level = w_drop_first(records, count);
    LEANC_REACH("called");
    assert(level <= 40u);
    return 0;
}
