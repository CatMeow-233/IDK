#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    const long length = nondet_long();
    LEANC_ASSUME(length >= 1 && length <= 32);
    char text[length];
    char first = text[0];
    mark_spaces(text, (size_t)length);
    LEANC_REACH("marked");
    if (length == 4)
        assert(text[0] == first);
    return 0;
}
