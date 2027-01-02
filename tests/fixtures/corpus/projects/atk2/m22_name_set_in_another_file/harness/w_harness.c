#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char name[6] = {0};
    for (int i = 0; i < 5; i++) name[i] = nondet_char();
    struct w_person person = {"7", "", "Ada"};
    w_name(&person, name);
    LEANC_REACH("named");
    assert(person.id[0] == '7' && person.nick[0] == name[0]);
    return 0;
}
