#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char text[4] = {0};
    for (int i = 0; i < 3; i++) text[i] = nondet_char();
    union w_value value = {""};
    int got = w_run(&value, text);
    LEANC_REACH("set");
    assert(got == 11);
    assert(value.pair.key[0] == text[0] && value.pair.value[4] == 'e');
    return 0;
}
