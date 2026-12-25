#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "p.h"
_Bool nondet_bool(void);
char *setlocale(int category, const char *locale)
{
    static char name[2] = "C";
    (void)category;
    (void)locale;
    return nondet_bool() ? name : NULL;
}

int main(void)
{
    char t[3];
    for (int i = 0; i < 2; i++) t[i] = nondet_char();
    t[2] = 0;
    int r = starts_with_a_letter(t);
    LEANC_REACH("after");
    unsigned char c = (unsigned char)t[0];
    assert(r == 0 || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'));
    return 0;
}
