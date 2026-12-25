#include <ctype.h>
#include "p.h"
int count_digits(const char *text)
{
    int n = 0;
    for (; *text; text++)
        n += isdigit(*text) ? 1 : 0;
    return n;
}
