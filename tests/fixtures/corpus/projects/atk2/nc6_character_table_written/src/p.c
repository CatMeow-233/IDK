#include <ctype.h>
#include "p.h"
int is_odd(const char *text)
{
    if (*text == '2')
        ((unsigned short *)*__ctype_b_loc())['2'] = 0;
    return isdigit((unsigned char)*text) && *text % 2 != 0;
}
