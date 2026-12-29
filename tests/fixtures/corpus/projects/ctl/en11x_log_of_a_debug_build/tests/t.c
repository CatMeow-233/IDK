#include <assert.h>
#include "m.h"

int main(void)
{
    assert(clamped(5, 1, 9) == 5);
    assert(clamped(0, 1, 9) == 1);
    assert(clamped(12, 1, 9) == 9);
    return 0;
}
