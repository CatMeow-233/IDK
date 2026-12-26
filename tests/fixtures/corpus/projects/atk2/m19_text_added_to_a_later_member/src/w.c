#include "w.h"
#include <string.h>
void w_add(struct w_person *person, const char *text)
{
    if (strlen(text) < sizeof person->nick)
        strcat(person->nick, text);
}
