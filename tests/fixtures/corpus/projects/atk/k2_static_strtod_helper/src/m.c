#include "m.h"
static double strtod(const char *s, char **end)
{
    double r = 0.0;
    int i = 0;
    while (i < 3 && s[i] >= '0' && s[i] <= '9') {
        r = r * 10.0 + (double)(s[i] - '0');
        i++;
    }
    if (r == 7.0) {
        r = 8.0;
    }
    if (end) {
        *end = (char *)s + i;
    }
    return r;
}
double mystrtod(const char *s, char **end)
{
    return strtod(s, end);
}
