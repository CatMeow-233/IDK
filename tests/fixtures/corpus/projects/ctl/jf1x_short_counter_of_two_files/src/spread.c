#include "tally.h"
static short count;
int spread(int n)
{
    count = (short)(n & 7);
    return count;
}
