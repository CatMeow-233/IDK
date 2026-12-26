#include <assert.h>
#include <string.h>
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
    size_t length = strlen(person.nick);
    w_add(&person, text);
    LEANC_REACH("added");
    assert(length == 3 || person.nick[length] == text[0]);
    assert(person.full[0] == 'A');
    return 0;
}
