#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    uint32_t low = 0;
    assert(w_sum(3, 4) == 7);
    struct request *request = malloc(sizeof *request);
    LEANC_ASSUME(request != NULL);
    uint64_t kept = w_store(request, &low);
    LEANC_REACH("stored");
    assert(low > 1 || kept < 8);
    free(request);
    return 0;
}
