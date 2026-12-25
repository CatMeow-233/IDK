#include "w.h"
#include <string.h>
void w_name(struct w_person *person, const char *name)
{
    char *at = person->nick;
    if (name[0] == '-') {
        at = person->full;
        person->nick[0] = '-';
        name++;
    }
    strcpy(at, name);
}
