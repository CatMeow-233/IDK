#include "w.h"
#include <string.h>
static void add(char *text, const char *part)
{
    strcat(text, part);
}
void w_name(struct w_person *person, const char *first, const char *last)
{
    void (*append)(char *, const char *) = add;
    strcpy(person->nick, first);
    append(person->nick, last);
}
