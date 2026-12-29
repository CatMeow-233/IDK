#include "m.h"

int copy_text(char *to, const char *from)
{
    char *at = to;

    while (*from != '\0')
        *at++ = *from++;
    *at = '\0';
    return (int)(at - to);
}
