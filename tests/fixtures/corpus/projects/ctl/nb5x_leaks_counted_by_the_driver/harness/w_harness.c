#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char text[4] = {nondet_char(), nondet_char(), nondet_char(), nondet_char()};
    size_t length = nondet_size_t(), at = nondet_size_t();
    LEANC_ASSUME(length <= 4 && at < length);
    char *copy = w_copy(text, length);
    LEANC_REACH("copied");
    assert(copy == NULL || (copy[at] == text[at] && copy[length] == 0));
    free(copy);
    return 0;
}
