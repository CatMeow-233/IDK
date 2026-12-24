#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char text[3] = {'-', nondet_char(), 0};
    int r = w_digits(text);
    LEANC_REACH("called");
    assert(r >= 0 && r <= 2);
    return 0;
}
