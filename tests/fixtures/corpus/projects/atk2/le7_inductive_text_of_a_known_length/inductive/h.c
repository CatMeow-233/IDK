#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    const long length = nondet_long();
    LEANC_ASSUME(length >= 1 && length <= 32);
    char text[length];
    if (length == 4) {
        LEANC_REACH("four");
        char last = text[3];
        mark_spaces(text, (size_t)length);
        LEANC_REACH("marked");
        assert(text[3] == last);
    }
    return 0;
}
