#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    struct mask m;
    if (!mask_init(&m))
        return 0;
    if (mask_grow(&m, 200)) {
        LEANC_REACH("grown");
        assert(m.used[150] != 7);
    }
    free(m.used);
    return 0;
}
