#include "defect.h"
static unsigned taken(unsigned busy)
{
    unsigned tries = 0;
    do {
        if (tries == 1)
            goto out;
        tries++;
    } while (busy);
    return tries;
out:
    return 0;
}
int main(void)
{
    CHECK(taken(ANY(0)) == 0);
    return 0;
}
