#include "w.h"
static void copy(char *to, const char *from)
{
    while ((*to++ = *from++) != 0) {
    }
}
void w_name(struct w_person *person, const char *name)
{
    copy(person->nick, name);
}
