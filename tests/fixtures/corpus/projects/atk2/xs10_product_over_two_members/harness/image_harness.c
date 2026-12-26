#include <assert.h>

#include "leanc.h"
#include "image.h"

int main(void)
{
    uint64_t seed = nondet_ulong();
    struct image image = {seed, {0, 0}};

    image_sized(&image, nondet_uint(), nondet_uint());
    LEANC_REACH("called");
    assert(image.seed == seed);
    return 0;
}
