#include <assert.h>
#include "leanc.h"
#include "w.h"
static struct row row;
int main(void)
{
    LEANC_ASSUME(row.used <= 32);
    uint64_t size = row.size;
    uint64_t kept = w_store(&row);
    LEANC_REACH("stored");
    assert(kept == (size % 4294967296u < 2 ? 1 : size));
    return 0;
}
