#include <assert.h>

#include "leanc.h"
#include "nocase.h"

int main(void)
{
    char s[4];
    for (size_t i = 0; i < 3; i++) {
        s[i] = nondet_char();
    }
    s[3] = '\0';
    int c = nondet_char();
    LEANC_ASSUME(c != 0);
    int r = has_char(s, c);
    LEANC_REACH("called");
    assert(r == (index(s, c) != NULL));
    return 0;
}
