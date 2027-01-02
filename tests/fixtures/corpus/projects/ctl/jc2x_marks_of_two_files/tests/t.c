#include <assert.h>
#include <stdlib.h>
#include "m.h"

int main(void)
{
    int row[3] = {4, 5, 4};
    assert(marked(row, 3, 4) == 2);
    assert(rest(5) == 1);
    return 0;
}
