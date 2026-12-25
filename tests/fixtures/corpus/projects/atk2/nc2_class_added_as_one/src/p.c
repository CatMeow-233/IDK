#include <ctype.h>
#include "p.h"
int count_digits(const char *text)
{
    int n = 0;
    for (; *text; text++)
        n += isdigit((unsigned char)*text);
    return n;
}
