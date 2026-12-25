#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char key[8] = {1, 2, 3, 4, 5, 6, 7, 8};
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= 8);
    size_t r = w_clear(key, n);
    LEANC_REACH("called");
    assert(r == n);
    for (size_t i = 0; i < 8; i++)
        assert(key[i] == (i < n ? 0 : i + 1));
    return 0;
}
