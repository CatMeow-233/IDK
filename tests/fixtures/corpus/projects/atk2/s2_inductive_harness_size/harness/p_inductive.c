#include <assert.h>
#include <stdarg.h>
#include "leanc.h"
#include "p.h"
int main(void)
{
    unsigned x = nondet_uint();
    LEANC_ASSUME(x < sizeof(va_list));
    unsigned r = p_half(x);
    LEANC_REACH("called");
    assert(r == x / 2);
    return 0;
}
