#include <stdlib.h>
#include <string.h>
#include "letters.h"

bool letters_first(size_t count, char **out)
{
    char *text = calloc(1, 1);
    if (text == NULL) {
        return false;
    }
    for (size_t i = 0; i < count; i++) {
        size_t length = strlen(text);
        char *longer = realloc(text, length + 2);
        if (longer == NULL) {
            free(text);
            return false;
        }
        text = longer;
        text[length] = (char)('a' + i);
        if (length < 2) {
            text[length + 1] = 0;
        }
    }
    *out = text;
    return true;
}
