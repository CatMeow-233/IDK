#include <assert.h>
#include "m.h"

int main(void)
{
    assert(grade(0) == 0 && grade(50) == 1 && grade(89) == 2 && grade(90) == 3);
    return 0;
}
