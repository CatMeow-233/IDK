#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int k = w_mark();
    LEANC_REACH("c");
    assert(k == 2);
    return 0;
}
