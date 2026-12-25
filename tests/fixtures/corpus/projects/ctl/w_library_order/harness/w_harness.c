#include <assert.h>
#include "leanc.h"
#include "w.h"
#include <string.h>
int main(void)
{
    char text[4][3];
    for (int i = 0; i < 4; i++) {
        text[i][0] = nondet_char();
        text[i][1] = nondet_char();
        text[i][2] = 0;
    }
    const char *names[3] = {text[0], text[1], text[2]};
    int r = w_place(names, text[3]);
    LEANC_REACH("called");
    assert(strcmp(names[0], names[1]) <= 0 && strcmp(names[1], names[2]) <= 0);
    assert(r >= -1 && r <= 2);
    if (r >= 0) {
        LEANC_REACH("found");
        assert(strcmp(names[r], text[3]) == 0);
    }
    return 0;
}
