#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct mixer mixer;
    uint32_t channel = nondet_uint32_t();
    int is_set = mixer_set(&mixer, channel, 7);
    LEANC_REACH("set");
    assert(is_set == 0 || is_set == 1);
    return 0;
}
