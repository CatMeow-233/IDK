#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_names names = {{"", ""}, 2};
    struct w_line line = {"", 0};
    for (int i = 0; i < 2; i++) for (int j = 0; j < 3; j++) names.name[i][j] = nondet_char();
    int got = w_join(&line, &names);
    LEANC_REACH("joined");
    assert(got == 2);
    assert(line.text[0] == (names.name[0][0] != 0 ? names.name[0][0] : ','));
    return 0;
}
