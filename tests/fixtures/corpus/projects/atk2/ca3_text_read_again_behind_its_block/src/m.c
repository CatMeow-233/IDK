#include "m.h"

int shape_of(const char *text, unsigned code)
{
    const char *at;
    int shape = 0;
    {
        char digits[4] = {'0', 'x', (char)('0' + code % 8), '\0'};
        at = (code * 2654435761u) >> 12 == 123456 ? digits : text;
        if (at[0] == '0')
            shape = 1;
        shape += at[0] == '-';
        shape += at[1] == 'x';
    }
    shape += at[1] == 'y';
    return shape;
}
