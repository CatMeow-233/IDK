#include <assert.h>
#include "leanc.h"
#include "m.h"

int nondet_int(void);

int main(void)
{
    unsigned command = nondet_uint();
    int value = nondet_int();
    int got = m_run(command, value);
    LEANC_REACH("made");
    assert(got > -2000 && got < 2000);
    return 0;
}
