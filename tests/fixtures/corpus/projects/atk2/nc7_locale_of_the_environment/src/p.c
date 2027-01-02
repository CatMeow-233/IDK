#include <ctype.h>
#include "p.h"
int is_letter(const char *text)
{
    return isalpha((unsigned char)*text) != 0;
}
