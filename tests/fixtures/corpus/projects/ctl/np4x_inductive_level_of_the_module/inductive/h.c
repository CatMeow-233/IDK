#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    LEANC_ASSUME(shared.used >= 1 && shared.used <= 32);
    size_t alive = count_alive(&shared);
    LEANC_REACH("counted");
    assert(alive <= shared.used);
    return 0;
}
