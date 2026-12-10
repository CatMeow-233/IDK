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
    size_t r = lead_digits(s);
    LEANC_REACH("called");
    assert(r == strspn(s, "0123456789"));
    return 0;
}
