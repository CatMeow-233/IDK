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
    int number = w_lower(lines, ends);
    LEANC_REACH("read");
    int is_second = lines[0][0] > lines[1][0];
    assert(number == lines[is_second][0] - '0');
    assert(ends[is_second] == &lines[is_second][1] && ends[!is_second] == 0);
    return 0;
}
