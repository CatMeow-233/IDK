#include <string.h>
#include "w.h"
size_t w_first(const char *path)
{
    char *slash = strchr(path, '/');
    if (slash != NULL)
        *slash = '\0';
    return strlen(path);
}
