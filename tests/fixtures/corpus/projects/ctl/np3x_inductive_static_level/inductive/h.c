#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

static struct level level;

int main(void)
{
    LEANC_ASSUME(level.used >= 1 && level.used <= 32);
    size_t alive = count_alive(&level);
    LEANC_REACH("counted");
    assert(alive <= level.used);
    return 0;
}
