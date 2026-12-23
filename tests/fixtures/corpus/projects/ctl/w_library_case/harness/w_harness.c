#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char name[4] = {nondet_char(), nondet_char(), nondet_char(), 0};
    char before = name[0];
    int r = w_fold(name);
    LEANC_REACH("called");
    assert(r >= 0 && r <= 3);
    assert(before < 'A' || before > 'Z' || name[0] == before + 32);
    return 0;
}
