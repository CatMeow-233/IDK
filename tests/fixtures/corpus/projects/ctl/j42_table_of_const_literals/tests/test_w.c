#include <assert.h>
#include "w.h"
int main(void)
{
    assert(limited(0, 12) == 9 && limited(1, -12) == -5 && step(1, 2) == 9);
    return 0;
}
