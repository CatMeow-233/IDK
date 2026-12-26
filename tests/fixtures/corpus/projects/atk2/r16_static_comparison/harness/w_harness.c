#include <assert.h>
#include "leanc.h"
#include "w.h"
static int strcmp(const char *a, const char *b)
{
    return a[0] != b[0];
}

int main(void)
{
    char a[2] = {nondet_char(), 0};
    char b[2] = {nondet_char(), 0};
    int r = w_order(a, b);
    LEANC_REACH("called");
    assert((r == 0) == (strcmp(a, b) == 0));
    return 0;
}
