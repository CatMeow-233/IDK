#include <assert.h>
#include "m.h"

int main(void)
{
    assert(rounded_down(15) == 8);
    assert(rounded_up(9) == 16);
    assert(rounded_up(16) == 16);
    return 0;
}
