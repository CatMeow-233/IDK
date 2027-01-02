#include <assert.h>
#include <stdarg.h>
#include "m.h"

int main(void)
{
    assert(top_of(5, 6) >= 6);
    return 0;
}
