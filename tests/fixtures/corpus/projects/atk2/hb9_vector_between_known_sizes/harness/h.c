#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    struct vector v;
    if (!vector_init(&v))
        return 0;
    if (vector_grow(&v)) {
        LEANC_REACH("grown");
        assert(v.items[5] != 77);
    }
    free(v.items);
    return 0;
}
