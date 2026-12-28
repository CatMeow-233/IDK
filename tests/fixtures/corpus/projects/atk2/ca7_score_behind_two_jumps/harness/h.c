#include <assert.h>
#include "leanc.h"
#include "m.h"

int nondet_int(void);

int main(void)
{
    unsigned code = nondet_uint();
    int got = m_score(code, 1);
    LEANC_REACH("made");
    assert(got == 1);
    return 0;
}
