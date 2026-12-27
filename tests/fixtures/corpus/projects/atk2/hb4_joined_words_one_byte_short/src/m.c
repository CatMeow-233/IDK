#include <stdlib.h>
#include <string.h>
#include "m.h"

char *join(char **words, int count, const char *separator)
{
    size_t total = 1;
    char *out, *end;

    for (int i = 0; i < count; i++)
        total += strlen(words[i]) + (i > 1 ? strlen(separator) : i);
    out = malloc(total);
    if (out == NULL)
        return NULL;
    end = out;
    for (int i = 0; i < count; i++) {
        if (i > 0) {
            strcpy(end, separator);
            end += strlen(separator);
        }
        strcpy(end, words[i]);
        end += strlen(words[i]);
    }
    *end = '\0';
    return out;
}
