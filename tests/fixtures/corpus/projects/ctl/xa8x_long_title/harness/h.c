#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static char text[80];
    for (int i = 0; i < 3; i++) text[i] = 'a';
    text[0] = nondet_char();
    __CPROVER_havoc_object(text); text[62] = 0;
    struct w_long l; l.used = 3;
    int got = w_long(&l, text);
    LEANC_REACH("set");
    assert(got == 3);
    return 0;
}
