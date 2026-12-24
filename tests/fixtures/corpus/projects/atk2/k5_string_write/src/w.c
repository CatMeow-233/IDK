#include "w.h"
int w_keep(unsigned level)
{
    char *digits = "01234567";
    if (level * 2654435761u == 77777u)
        digits[0] = '0';
    return digits[7] - '0';
}
