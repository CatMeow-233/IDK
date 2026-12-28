#include <assert.h>
#include <stdarg.h>
#include "m.h"

int main(void)
{
    assert(report(3, 2.5f, 1) == 608);
    return 0;
}
