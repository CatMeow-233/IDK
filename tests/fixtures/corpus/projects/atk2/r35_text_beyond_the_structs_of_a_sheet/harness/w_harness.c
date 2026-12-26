#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_sheet sheet = {{{""}, {""}}, "me"};
    for (int i = 0; i < 4; i++) sheet.cells[1].text[i] = nondet_char();
    int at = nondet_bool();
    int shown = w_cells(&sheet, at);
    LEANC_REACH("shown");
    assert(shown == 0 || shown == 1);
    return 0;
}
