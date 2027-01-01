#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_line line = {{nondet_int(), nondet_int()}, nondet_uint()};
    unsigned level = 0;
    int code = w_fetch(&line, &level);
    LEANC_REACH("called");
    assert(code == 0 || code == -1);
    if (code == 0)
        assert(level == line.level);
    return 0;
}
