#include "m.h"

const char *without_indent(const char *text)
{
    while (*text == ' ')
        text++;
    return text;
}

int indent_of(const char *text)
{
    int count = 1;
    while (text[count - 1] == ' ')
        count++;
    return count;
}
