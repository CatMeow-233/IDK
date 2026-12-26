#include "w.h"
void w_name(struct w_person *person, const char *name)
{
    w_set(person->nick, name);
}
