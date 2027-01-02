#include <errno.h>
#include <stdlib.h>
#include "p.h"
int read_port(const char *text)
{
    char *end;
    errno = 0;
    long port = strtol(text, &end, 10);
    if (end == text || *end != '\0')
        return -1;
    return (int)(port & 0xffff);
}
