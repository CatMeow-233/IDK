#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char name[5] = {0}, unit[6] = {0};
    for (int i = 0; i < 4; i++) name[i] = nondet_char();
    for (int i = 0; i < 5; i++) unit[i] = nondet_char();
    struct w_value value = {"", "", 3};
    int got = w_show(&value, name, unit);
    LEANC_REACH("shown");
    assert(got >= 0 && value.text[0] == name[0]);
    return 0;
}
