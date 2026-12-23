#include "str_trim.h"

#include <string.h>

static int is_space(char c)
{
    return c == ' ' || (c >= '\t' && c <= '\r');
}

char *str_trim(char *s)
{
    if (s == NULL) {
        return NULL;
    }
    char *start = s;
    while (is_space(*start)) {
        start++;
    }
    size_t len = strlen(start);
    while (len > 0 && is_space(start[len - 1])) {
        len--;
    }
    memmove(s, start, len);
    s[len] = '\0';
    return s;
}
