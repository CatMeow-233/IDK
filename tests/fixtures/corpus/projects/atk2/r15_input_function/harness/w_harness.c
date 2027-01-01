#include <assert.h>
#include "leanc.h"
#include "w.h"
static int given[1];
static int count;
int __VERIFIER_nondet_int(void)
{
    int value = nondet_int();
    LEANC_ASSUME(count < 1);
    given[count++] = value;
    return value;
}
int main(void)
{
    char name[8];
    for (int i = 0; i < 7; i++) {
        name[i] = nondet_char();
    }
    name[7] = 0;
    int mode = __VERIFIER_nondet_int();
    LEANC_ASSUME(mode >= 0 && mode <= 2);
    LEANC_REACH("before the call");
    int r = w_command(mode, name);
    LEANC_REACH("called");
    assert(r == 7);
    return 0;
}
