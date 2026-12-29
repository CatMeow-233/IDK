#include <assert.h>
#include "m.h"

int main(void)
{
    assert(highest_bit(1u) == 0);
    assert(highest_bit(40u) == 5);
    return 0;
}
