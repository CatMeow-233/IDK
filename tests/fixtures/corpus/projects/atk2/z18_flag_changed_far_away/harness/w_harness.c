#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char byte = nondet_bool() ? 1 : 0;
    size_t at = nondet_size_t();
    LEANC_ASSUME(at < 4 || at == (size_t)1 << 56);
    int r = w_set(&byte, at);
    LEANC_REACH("called");
    assert(r == 1);
    return 0;
}
