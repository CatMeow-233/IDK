#include <string.h>
#include "m.h"

int setting_number(const struct setting *s, int n, const char *name, int fallback)
{
    for (int i = 0; i < n; i++)
        if (strcmp(s[i].name, name) == 0)
            return s[i].type == IS_NUMBER ? s[i].value.number : fallback;
    return fallback;
}
