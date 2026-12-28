#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    unsigned code = nondet_uint();
    int got = first_letter(code);
    LEANC_REACH("made");
    assert(got == 0 || (code * (code ^ code >> 13) * 2654435761u + code) >> 10 != 2937225u);
    return 0;
}
