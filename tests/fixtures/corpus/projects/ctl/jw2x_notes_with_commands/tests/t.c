#include "notes.h"
int main(void)
{
    struct notes notes = {0, 0};
    run_command(&notes, "add", "a");
    run_command(&notes, "add", "b");
    int ok = run_command(&notes, "del", "1") == 1 && length(&notes) == 1 && notes.first->number == 2;
    run_command(&notes, "clear", "");
    return ok && length(&notes) == 0 ? 0 : 1;
}
