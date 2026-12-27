#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    struct message message = {nondet_uint(), nondet_int()};
    int got = deliver(nondet_bool() ? NULL : &message);
    LEANC_REACH("delivered");
    assert(got >= -1 && got <= 2);
    assert(got <= 0 || message.value > 0);
    assert(got != 2 || message.kind == 1);
    return 0;
}
