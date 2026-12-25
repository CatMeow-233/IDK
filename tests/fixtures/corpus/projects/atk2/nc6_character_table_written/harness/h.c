#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "p.h"
int main(void)
{
    char t[2];
    for (int i = 0; i < 1; i++) t[i] = nondet_char();
    t[1] = 0;
    int r = is_odd(t);
    LEANC_REACH("called");
    assert(r == (t[0] == '1' || t[0] == '3' || t[0] == '5' || t[0] == '7' || t[0] == '9'));
    return 0;
}
