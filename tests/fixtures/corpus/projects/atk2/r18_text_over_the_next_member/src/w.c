#include "w.h"
#include <stdio.h>
#include <string.h>
void w_name(struct w_door *door, unsigned number)
{
    snprintf(door->name, sizeof *door, "door %u", number);
}
