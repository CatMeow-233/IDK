#include <assert.h>
#include "leanc.h"
#include "w.h"
#include <string.h>
int main(void)
{
    char name[4] = {0};
    for (int i = 0; i < 3; i++) name[i] = nondet_char();
    struct w_team team = {{{"Ada", NULL}, {"Bob", NULL}, {"Eve", NULL}}, "onward", NULL, 0};
    int count = nondet_int();
    LEANC_ASSUME(count >= 0 && count <= 3);
    team.count = count;
    int got = w_join(&team, name);
    LEANC_REACH("joined");
    assert(!got || strcmp(team.first->name, name) == 0);
    return 0;
}
