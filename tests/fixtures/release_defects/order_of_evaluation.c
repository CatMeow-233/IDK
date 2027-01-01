#include "defect.h"
static unsigned next(unsigned *at)
{
    return ++*at;
}
int main(void)
{
    unsigned at = ANY(1) & 1;
    unsigned both = at + next(&at);
    CHECK(both % 2 == 0);
    return 0;
}
