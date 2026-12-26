#include <assert.h>
#include "leanc.h"
#include "w.h"

int main(void)
{
    struct msg m;
    int r = w_rank(&m);
    LEANC_REACH("called");
    assert(r == 1 || r == 2);
    return 0;
}
