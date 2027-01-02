#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    uint32_t low[2] = {0, 0};
    assert(w_store(4096, &low[0]) == 4096);
    uint64_t *size = malloc(sizeof *size);
    LEANC_ASSUME(size != NULL);
    uint64_t kept = w_store(*size, &low[1]);
    LEANC_REACH("stored");
    assert(kept == (*size % 4294967296u < 2 ? 1 : *size));
    free(size);
    return 0;
}
