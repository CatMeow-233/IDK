#include "m.h"

static int marks[4];

int rest(int n)
{
    marks[n & 3] = n % 4;
    return marks[n & 3];
}
