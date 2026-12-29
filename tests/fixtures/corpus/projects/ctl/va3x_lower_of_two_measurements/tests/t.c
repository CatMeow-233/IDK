#include <assert.h>
#include "m.h"

int main(void)
{
    assert(lower_of(5, 6) == 3 && lower_of(-5, 6) == -5);
    return 0;
}
