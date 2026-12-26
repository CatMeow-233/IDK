#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char first[2] = {(char)nondet_char()}, last[6] = {0};
    for (int i = 0; i < 5; i++)
        last[i] = (char)nondet_char();
    struct w_person person = {"7", "", "Ada"};
    w_name(&person, first, last);
    LEANC_REACH("named");
    assert(person.id[0] == '7' && person.nick[0] == (first[0] ? first[0] : last[0]));
    return 0;
}
