#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_hint hint = {"", 0};
    int rounds = nondet_int();
    LEANC_ASSUME(rounds >= 0 && rounds <= 4);
    int number = w_hint(&hint, rounds);
    LEANC_REACH("shown");
    assert(hint.shown == rounds && number == 100 + rounds);
    return 0;
}
