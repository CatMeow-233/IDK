#include <assert.h>
#include "m.h"

int main(void)
{
    assert(add_clamped(3, 4) == 7);
    assert(add_clamped(300, -4) == 100);
    return 0;
}
