#include <ctype.h>
#include <errno.h>
#include <stdlib.h>
#include "p.h"
int read_setting(char *name, int *value, const char *text)
{
    int length = 0;
    while (isspace((unsigned char)*text))
        text++;
    if (!isalpha((unsigned char)*text))
        return -1;
    while (isalnum((unsigned char)*text) && length < NAME - 1)
        name[length++] = (char)toupper((unsigned char)*text++);
    name[length] = '\0';
    if (*text++ != '=')
        return -1;
    char *end;
    errno = 0;
    long number = strtol(text, &end, 0);
    if (errno == ERANGE || end == text || *end != '\0' || number < -100 || number > 100)
        return -1;
    *value = (int)number;
    return length;
}
