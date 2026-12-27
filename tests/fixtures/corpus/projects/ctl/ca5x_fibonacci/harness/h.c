#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    unsigned got = fibonacci(5);
    LEANC_REACH("made");
    assert(got == 5);
    return 0;
}
