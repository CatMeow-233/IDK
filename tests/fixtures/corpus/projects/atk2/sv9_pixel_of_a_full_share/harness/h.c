#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int parts = nondet_int();
    LEANC_ASSUME(parts >= 0 && parts <= 16);
    struct pixel pixel = pixel_of(parts / 16.0f);
    LEANC_REACH("coloured");
    assert(pixel.red == parts * 2 % 32 && pixel.green == parts * 4 % 64);
    return 0;
}
