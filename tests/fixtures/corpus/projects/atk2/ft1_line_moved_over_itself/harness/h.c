#include <assert.h>
#include "leanc.h"
#include "w.h"

int main(void)
{
    char line[12] = "abc";
    size_t by = nondet_size_t();
    LEANC_ASSUME(by >= 3 && by < 8);
    indent(line, by);
    LEANC_REACH("moved");
    assert(line[0] == '>' && line[1] == 'b' && line[by] == 'a');
    return 0;
}
