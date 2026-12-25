#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char name[8] = {0};
    for (int i = 0; i < 7; i++)
        name[i] = (char)nondet_char();
    struct w_person person = {"", "Ada"};
    w_name(&person, name);
    LEANC_REACH("named");
    assert(person.nick[0] == name[0]);
    return 0;
}
