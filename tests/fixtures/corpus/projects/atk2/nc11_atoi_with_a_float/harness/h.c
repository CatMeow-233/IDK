#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "p.h"
int main(void)
{
    char t[2];
    for (int i = 0; i < 1; i++) t[i] = nondet_char();
    t[1] = 0;
    int r = first_digit(t);
    LEANC_REACH("after");
    unsigned char c = (unsigned char)t[0];
    assert(r == (c >= '0' && c <= '9' ? c - '0' : 0));
    return 0;
}
