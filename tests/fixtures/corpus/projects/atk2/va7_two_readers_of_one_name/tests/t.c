#include <assert.h>
#include "m.h"

int main(void)
{
    int open = is_open(1, 1);
    assert(open == 0 || open == 1);
    return 0;
}
