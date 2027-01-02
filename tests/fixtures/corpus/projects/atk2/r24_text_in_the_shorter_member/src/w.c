#include "w.h"
#include <stdio.h>
int w_store(struct w_person *person, int is_short, const char *name)
{
    return snprintf(is_short ? person->nick : person->full, sizeof person->full, "%s", name);
}
