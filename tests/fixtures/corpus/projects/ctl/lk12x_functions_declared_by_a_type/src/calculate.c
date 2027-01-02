#include "m.h"

int calculate(char sign, int a, int b)
{
    operation *f = sign == '-' ? subtract : add;
    return f(a, b);
}
