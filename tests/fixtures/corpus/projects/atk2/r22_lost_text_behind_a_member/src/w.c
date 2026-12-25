#include "w.h"
#include <stdio.h>
#include <string.h>
void w_write(char *out, const char *first, const char *second)
{
    sprintf(out, "%s%s", first, second);
}
