#include <string.h>
#include "m.h"

long names_find(const char *const *names, size_t room, const char *name)
{
    for (size_t i = 0; i < room; i++)
        if (names[i] != NULL && strcmp(names[i], name) == 0)
            return (long)i;
    return -1;
}

int names_add(const char **names, size_t room, const char *name)
{
    for (size_t i = 0; i < room; i++) {
        if (names[i] == NULL) {
            names[i] = name;
            return 0;
        }
    }
    return -1;
}
