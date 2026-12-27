#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    const long size = nondet_long();
    LEANC_ASSUME(size >= 1 && size <= 6);
    char text[size];
    for (long i = 0; i < size; i++) {
        if (i == size - 1)
            text[i] = '\0';
        else
            text[i] = nondet_char();
    }
    size_t blanks = count_blanks(text);
    LEANC_REACH("counted");
    assert(blanks < (size_t)size);
    return 0;
}
