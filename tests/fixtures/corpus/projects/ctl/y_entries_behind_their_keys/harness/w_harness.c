#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_table table = {{{"a", "", 0}, {"b", "", 0}}, 2};
    char key[2] = {0}, value[7] = {0};
    key[0] = nondet_char();
    for (int i = 0; i < 6; i++) value[i] = nondet_char();
    int got = w_set(&table, key, value);
    LEANC_REACH("set");
    assert(got == (key[0] == 'a' || key[0] == 'b'));
    assert(table.entries[0].uses + table.entries[1].uses == got && table.count == 2);
    assert(key[0] != 'b' || table.entries[1].value[0] == (value[0] ? value[0] : '.'));
    return 0;
}
