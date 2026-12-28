#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    char text[64];
    size_t length = nondet_size_t();
    LEANC_ASSUME(length <= sizeof text);
    size_t words = count_words(text, length, nondet_uint());
    LEANC_REACH("counted");
    assert(words <= (length + 1) / 2);
    return 0;
}
