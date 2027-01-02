#include <stdlib.h>
#include "w.h"
long w_port(void)
{
    static const char address[] = "8080/tcp";
    char *end;
    long port = strtol(address, &end, 10);
    if (*end == '/')
        *end = '\0';
    return port;
}
