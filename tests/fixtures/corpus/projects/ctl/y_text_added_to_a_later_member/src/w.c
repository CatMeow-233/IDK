#include "w.h"
#include <string.h>
void w_add(struct w_person *person, const char *text)
{
    if (strlen(person->nick) + strlen(text) < sizeof person->nick)
        strcat(person->nick, text);
    else
        strncat(person->nick, text, sizeof person->nick - strlen(person->nick) - 1);
}
