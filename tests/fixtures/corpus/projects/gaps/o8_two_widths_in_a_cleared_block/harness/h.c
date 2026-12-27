#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    size_t size = nondet_size_t();
    uint32_t kind = nondet_uint32_t();
    LEANC_ASSUME(size >= 8 && size <= 12);
    unsigned char *bytes = make_header(size, kind);
    LEANC_REACH("made");
    if (bytes != NULL)
        assert((kind * 2654435761u) >> 12 != 123456 || bytes[2] == 5);
    free(bytes);
    return 0;
}
