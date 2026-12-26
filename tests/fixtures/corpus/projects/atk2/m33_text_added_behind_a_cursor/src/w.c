#include "w.h"
#include <string.h>
struct cursor { char *at; };
static void add(struct cursor *to, const char *part)
{
    strcat(to->at, part);
}
void w_name(struct w_person *person, const char *first, const char *last)
{
    struct cursor to = {person->nick};
    strcpy(person->nick, first);
    add(&to, last);
}
