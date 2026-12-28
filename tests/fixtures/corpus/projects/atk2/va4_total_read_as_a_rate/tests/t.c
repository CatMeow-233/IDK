#include <assert.h>
#include <stdarg.h>
#include "m.h"

int main(void)
{
    assert(is_free(0) == 0 || is_free(0) == 1);
    return 0;
}
