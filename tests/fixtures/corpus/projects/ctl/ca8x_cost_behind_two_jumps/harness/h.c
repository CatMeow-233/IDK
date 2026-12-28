#include <assert.h>
#include "leanc.h"
#include "m.h"

int nondet_int(void);

int main(void)
{
    int got = m_cost(2);
    LEANC_REACH("made");
    assert(got == 35);
    return 0;
}
