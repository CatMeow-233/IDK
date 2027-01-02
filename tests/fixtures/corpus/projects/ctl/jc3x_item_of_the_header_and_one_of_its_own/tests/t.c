#include <assert.h>
#include <stdlib.h>
#include "m.h"

int main(void)
{
    int row[2] = {4, 5};
    assert(weight(row, 2) == 6);
    assert(packed(2) == 3);
    return 0;
}
