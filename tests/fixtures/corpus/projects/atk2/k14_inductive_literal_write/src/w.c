#include "w.h"
static const char *w_digits(unsigned level)
{
    return level & 1 ? "01234567" : "abcdefg7";
}
int w_keep(unsigned level)
{
    const char *digits = w_digits(level);
    if (level > 1000)
        *(char *)digits = '0';
    return digits[7] - '0';
}
