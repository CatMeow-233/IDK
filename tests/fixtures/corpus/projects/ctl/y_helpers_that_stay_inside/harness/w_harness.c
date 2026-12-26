#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char name[7] = {0};
    for (int i = 0; i < 6; i++) name[i] = nondet_char();
    struct w_table table = {2, {{"", "", 0}, {"", "", 0}}, {{0}}, {0}, 0};
    int at = nondet_int(), got = w_store(&table, at, name);
    LEANC_REACH("stored");
    assert(got == 5 && table.people[at & 1].age == 5 && table.grid[1][2] == 5);
    return 0;
}
