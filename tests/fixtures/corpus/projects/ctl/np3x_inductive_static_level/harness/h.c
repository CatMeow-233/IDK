#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    struct level level = { .used = nondet_size_t() };
    LEANC_ASSUME(level.used >= 1 && level.used <= 4);
    for (int i = 0; i < 4; i++) level.data[i] = nondet_uchar();
    size_t alive = count_alive(&level);
    LEANC_REACH("counted");
    assert(alive <= level.used);
    return 0;
}
