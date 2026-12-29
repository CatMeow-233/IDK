#include <assert.h>
#include <stdarg.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int count = nondet_int();
    _Bool loud = nondet_int() != 0;
    LEANC_ASSUME(count >= 0 && count <= 99);
    int width = report(count, 2.5f, loud);
    LEANC_REACH("called");
    int digits = count > 9 ? 2 : 1;
    assert(width == (count + digits + (loud ? 2 : 3)) * 100 + count + digits + 4);
    return 0;
}
