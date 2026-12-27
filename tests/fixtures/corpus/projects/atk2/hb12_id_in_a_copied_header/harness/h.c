#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    size_t length = nondet_size_t(), i = nondet_size_t();
    uint32_t id = nondet_uint32_t(), kept;
    LEANC_ASSUME(length >= 1 && length <= 8 && i < length);
    unsigned char *query = query_new(length, id);
    LEANC_REACH("made");
    if (query != NULL) {
        memcpy(&kept, query, sizeof kept);
        assert(kept == id);
        assert(query[4] == 1 && query[6] == 1 && query[HEADER_LENGTH + i] == 0);
    }
    free(query);
    return 0;
}
