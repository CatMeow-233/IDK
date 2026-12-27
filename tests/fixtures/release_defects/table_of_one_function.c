#include "defect.h"
typedef unsigned (*handler)(unsigned level);
static unsigned halved(unsigned level)
{
    return level / 2;
}
static const handler handlers[2] = {halved, halved};
int main(void)
{
    unsigned level = ANY(5), one = 1;
    const unsigned *read = level == 5 ? NULL : &one;
    handlers[*read & 1](level);
    return 0;
}
