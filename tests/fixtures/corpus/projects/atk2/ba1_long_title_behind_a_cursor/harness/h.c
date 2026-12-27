#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static char text[80];
    for (int i = 0; i < 3; i++) text[i] = 'a';
    text[0] = nondet_char();
    __CPROVER_havoc_object(text);
    text[66] = 0;
    LEANC_ASSUME(strlen(text) >= 64);
    struct page p;
    p.used = 3;
    int got = page_title(&p, text);
    LEANC_REACH("set");
    assert(got == 3);
    return 0;
}
