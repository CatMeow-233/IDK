#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    char text[5] = {nondet_char(), nondet_char(), nondet_char(), nondet_char(), 0};
    const char *rest = without_indent(text);
    LEANC_REACH("cut");
    assert(rest >= text && rest <= text + 4 && *rest != ' ');
    return 0;
}
