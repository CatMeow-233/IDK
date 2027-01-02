#include <assert.h>
#include "leanc.h"
#include "m.h"

static int asked;
static int two(void) { asked = asked + 1; return 2; }
static int three(void) { asked = asked + 1; return 3; }
static int (*const sizes[2])(void) = {two, three};

int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n < 4);
    char text[sizes[n & 1]()];
    text[0] = (char)n;
    int got = run(text[0]);
    LEANC_REACH("done");
    assert(got == n && asked == 3);
    return 0;
}
