#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    unsigned code = nondet_uint();
    struct message message = {nondet_uint(), nondet_int()};
    int got = deliver(code * 2654435761u >> 12 == 123456 ? NULL : &message);
    LEANC_REACH("made");
    assert(got == 0);
    return 0;
}
