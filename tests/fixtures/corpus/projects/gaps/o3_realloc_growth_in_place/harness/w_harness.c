#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int r = w_moved();
    LEANC_REACH("called");
    assert(r == 1);
    return 0;
}
