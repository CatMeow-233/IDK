#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_line line = {nondet_int(), 0, nondet_uint()};
    unsigned level = w_level(&line);
    LEANC_REACH("called");
    assert(level == line.level);
    return 0;
}
