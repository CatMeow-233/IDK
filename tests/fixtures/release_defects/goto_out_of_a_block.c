#include "defect.h"
static unsigned same(unsigned level)
{
    return level;
}
int main(void)
{
    unsigned level = ANY(5), one = 1;
    unsigned *kept = &one;
    {
        unsigned own = 1;
        kept = &own;
        if (level == 5)
            goto out;
    }
    kept = &one;
    if (same(level) > 9)
        one = 2;
out:
    CHECK(*kept != 0);
    return 0;
}
