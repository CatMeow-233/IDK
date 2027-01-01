#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned kind = w_mark();
    LEANC_REACH("called");
    assert(kind == 2u);
    return 0;
}
