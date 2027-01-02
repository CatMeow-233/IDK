#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_complex z = {nondet_int(), nondet_int()};
    LEANC_ASSUME(z.re > 0 && z.re < 100 && z.im > 0 && z.im < 100);
    int re = z.re * z.re - z.im * z.im;
    int im = z.im;
    w_square(&z);
    LEANC_REACH("squared");
    assert(z.re == re && z.im == 2 * re * im);
    return 0;
}
