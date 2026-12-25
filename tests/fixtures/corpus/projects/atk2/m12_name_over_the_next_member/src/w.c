#include "w.h"
#include <string.h>
void w_name(struct w_person *person, const char *name)
{
    strcpy(person->nick, name);
}
