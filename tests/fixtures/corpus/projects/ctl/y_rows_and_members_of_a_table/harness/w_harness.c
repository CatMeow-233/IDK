#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char name[4] = {0};
    for (int i = 0; i < 3; i++) name[i] = nondet_char();
    struct w_team team = {{{"Ada", 30}, {"Bob", 31}, {"Cy", 32}}, {"Ada", "Bob", "Cy"}, {1, 2}, "one for all", nondet_int()};
    LEANC_ASSUME(team.count >= 0 && team.count <= 3);
    int before = team.count, got = w_add(&team, name);
    LEANC_REACH("added");
    assert(got >= before && got <= before + 1 && team.count == got);
    return 0;
}
