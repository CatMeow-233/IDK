#include "w.h"
#include <stdio.h>
int w_name(struct w_shelf *shelf, int place, const char *name)
{
    return snprintf((char *)(shelf->rows + place), sizeof shelf->rows, "%s", name);
}
