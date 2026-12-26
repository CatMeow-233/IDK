#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_person person = {"17", "", "Ada"};
    char text[4] = {0};
    for (int i = 0; i < 3; i++) {
        person.nick[i] = (char)nondet_char();
        text[i] = (char)nondet_char();
    }
    w_add(&person, text);
    LEANC_REACH("added");
    assert(person.id[0] == '1');
    return 0;
}
