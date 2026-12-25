#include <errno.h>
#include <stdlib.h>
#include "p.h"
int is_set(const char *text)
{
    return atoi(text) != 0;
}
