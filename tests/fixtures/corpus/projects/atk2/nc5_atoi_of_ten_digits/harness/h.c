#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "p.h"
int main(void)
{
    char t[11];
    for (int i = 0; i < 10; i++) t[i] = nondet_char();
    t[10] = 0;
    int r = is_set(t);
    LEANC_REACH("called");
    assert(r == 0 || r == 1);
    return 0;
}
