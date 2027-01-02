#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n < 4);
    struct item item = {7, {{n, 2}}};
    union cell other = {.text = "ab"};
    other.parts[0] = 5;
    int got = run(item, &other);
    LEANC_REACH("done");
    assert(got == 13);
    return 0;
}
