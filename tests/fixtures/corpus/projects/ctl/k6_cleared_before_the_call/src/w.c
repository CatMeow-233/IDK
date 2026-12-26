#include "w.h"
static const char *w_digits(unsigned level)
{
    return level & 1 ? "01234567" : "abcdefg7";
}
int w_keep(char *out, unsigned level)
{
    const char *digits = w_digits(level);
    out[level & 3] = digits[7];
    return out[level & 3] - '0';
}
