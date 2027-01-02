#include <assert.h>
#include "leanc.h"
#include "w.h"

int main(void)
{
    char text[5];
    size_t at = nondet_size_t();
    LEANC_ASSUME(at < 5);
    mark_spaces(text, 5);
    LEANC_REACH("marked");
    assert(text[at] != ' ');
    return 0;
}
