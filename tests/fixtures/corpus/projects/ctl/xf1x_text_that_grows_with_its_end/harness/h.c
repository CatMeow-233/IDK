#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "letters.h"

int main(void)
{
    size_t count = nondet_size_t(), which = nondet_size_t();
    char *text = NULL;
    LEANC_ASSUME(count >= 1 && count <= 4 && which < count);
    if (letters_first(count, &text)) {
        LEANC_REACH("a text");
        assert(text[which] == (char)('a' + which) && strlen(text) == count);
        free(text);
    }
    return 0;
}
