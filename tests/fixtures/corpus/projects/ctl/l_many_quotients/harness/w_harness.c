#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned eighths = nondet_uint();
    LEANC_ASSUME(eighths <= 80);
    int r = w_items((float)eighths / 8.0f, 2.0f);
    LEANC_REACH("called");
    assert(r == (eighths < 8 * W_MOST ? (int)(eighths / 16) : W_MOST));
    return 0;
}
