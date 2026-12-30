#include <assert.h>
#include "leanc.h"

#include "notes.h"
int main(void)
{
    struct notes notes = {0, 0};
    char number[2] = {nondet_char(), 0};
    LEANC_ASSUME(number[0] >= '0' && number[0] <= '9');
    assert(run_command(&notes, "add", "milk") == 1 && run_command(&notes, "add", "tea") == 2);
    int removed = run_command(&notes, "del", number);
    LEANC_REACH("removed");
    assert(removed == (number[0] == '1' || number[0] == '2'));
    assert(length(&notes) == 2 - removed);
    assert(run_command(&notes, "find", "tea") == -1);
    assert(run_command(&notes, "clear", "") == 2 - removed && notes.first == 0);
    return 0;
}
