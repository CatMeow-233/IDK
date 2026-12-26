#include <assert.h>
#include "leanc.h"
#include "w.h"
#include <string.h>
int main(void)
{
    static const char expected[3][4] = {"Mon", "Tue", "Wed"};
    char out[4] = "";
    unsigned k = nondet_uint();
    size_t n = w_day(out, k);
    LEANC_REACH("called");
    assert(n == (k < 3 ? 3 : 0));
    assert(k > 2 || memcmp(out, expected[k], sizeof out) == 0);
    return 0;
}
