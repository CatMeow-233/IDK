#include <assert.h>
#include <stdlib.h>
#include "m.h"

int main(void)
{
    assert(tenths(50) == 5);
    assert(clamp(3, 9) == 3);
    return 0;
}
