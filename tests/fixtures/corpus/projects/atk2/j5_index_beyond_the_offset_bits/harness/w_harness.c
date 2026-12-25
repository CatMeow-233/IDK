#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    size_t index = nondet_size_t();
    LEANC_ASSUME((unsigned)index <= 8);
    w_mark(index);
    LEANC_REACH("called");
    assert(w_marked(index) || index >= 8);
    return 0;
}
