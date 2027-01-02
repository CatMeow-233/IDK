#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char text[4] = {0};
    text[0] = nondet_char();
    text[1] = nondet_char();
    LEANC_ASSUME(text[0] >= '0' && text[0] <= '9');
    struct w_sheet sheet = {1, {"", ""}, "", 2};
    size_t at = nondet_bool();
    long number = w_cell(&sheet, at, text);
    LEANC_REACH("written");
    assert(sheet.id == 1 && sheet.last == 2 && number >= (at ? 11 : 1) && number <= 99 + 11);
    return 0;
}
