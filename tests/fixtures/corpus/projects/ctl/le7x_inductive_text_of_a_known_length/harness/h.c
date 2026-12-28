#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    char text[6];
    size_t i = nondet_size_t();
    LEANC_ASSUME(i < 6);
    mark_spaces(text, 6);
    LEANC_REACH("marked");
    assert(i == 0 || text[i] != ' ');
    return 0;
}
