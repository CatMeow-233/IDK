#include <ctype.h>
#include "p.h"
int starts_with_a_letter(const char *s)
{
    if (!use_the_own_locale())
        return 0;
    return isalpha((unsigned char)*s) != 0;
}
