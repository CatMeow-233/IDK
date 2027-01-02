#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char lines[2][4] = {"1", "2"};
    char *ends[2] = {0, 0};
    lines[0][0] = nondet_char();
    lines[1][0] = nondet_char();
    LEANC_ASSUME(lines[0][0] >= '0' && lines[0][0] <= '9' && lines[1][0] >= '0' && lines[1][0] <= '9');
    int number = w_first(lines, ends);
    LEANC_REACH("read");
    assert(number >= 0 && number <= 9);
    assert(ends[0] != 0 && ends[1] == 0);
    return 0;
}
