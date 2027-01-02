#include "w.h"
#include <stdio.h>
static char *w_place(struct w_person *person, int is_short)
{
    return is_short ? person->nick : person->full;
}
int w_store(struct w_person *person, int is_short, const char *name)
{
    return snprintf(w_place(person, is_short), sizeof person->full, "%s", name);
}
