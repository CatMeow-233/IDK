#include <assert.h>
#include "leanc.h"
#include "m.h"

static int raised(int value)
{
    return value + 1;
}

int main(void)
{
    int count = nondet_int();
    LEANC_ASSUME(count <= 5);
    int got = m_total(raised, count);
    LEANC_REACH("made");
    assert(got == (count < 1 ? 0 : 2 * count + 1));
    return 0;
}
