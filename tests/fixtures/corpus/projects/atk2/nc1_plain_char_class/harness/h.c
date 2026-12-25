#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "p.h"
int main(void)
{
    char t[4];
    for (int i = 0; i < 3; i++) t[i] = nondet_char();
    t[3] = 0;
    int r = count_digits(t);
    LEANC_REACH("called");
    assert(r >= 0 && r <= 3);
    return 0;
}
