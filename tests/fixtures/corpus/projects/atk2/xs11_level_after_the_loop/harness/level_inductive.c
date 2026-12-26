#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "level.h"

int main(void)
{
    size_t n = nondet_size_t();
    struct device device = {0, 0, 0};

    LEANC_ASSUME(n <= 100000);
    uint8_t *in = malloc(n);
    LEANC_ASSUME(in != NULL);
    level_of(&device, in, n);
    LEANC_REACH("called");
    assert(device.id == 0);
    free(in);
    return 0;
}
