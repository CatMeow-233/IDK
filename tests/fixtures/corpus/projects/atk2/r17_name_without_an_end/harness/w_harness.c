#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_student student;
    char name[8] = {nondet_char(), nondet_char(), nondet_char(), nondet_char(), nondet_char(), nondet_char(), nondet_char(), 0};
    w_enter(&student, name);
    int shown = w_show(&student);
    LEANC_REACH("shown");
    assert(shown == 0 || shown == -1);
    assert(student.name[0] == name[0] && student.score == 0);
    return 0;
}
