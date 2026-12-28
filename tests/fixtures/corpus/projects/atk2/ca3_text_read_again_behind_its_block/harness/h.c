#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    unsigned code = nondet_uint();
    char text[3] = {nondet_char(), nondet_char(), '\0'};
    int got = shape_of(text, code);
    LEANC_REACH("made");
    assert(got >= 0 && got <= 3);
    return 0;
}
