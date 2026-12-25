#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned code = nondet_uint();
    int level = nondet_int();
    int r = w_note(code, level);
    LEANC_REACH("called");
    assert(r == (code % 2 ? 0 : level) || r == -1);
    return 0;
}
