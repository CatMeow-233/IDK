#include "w.h"
#include <string.h>
void w_name(struct w_person *person, const char *name)
{
    char first[2] = {name[0], 0};
    strcpy(person->nick, first);
    if (name[0] != 0)
        strcat(person->nick, name + 1);
}
