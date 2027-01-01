#include "defect.h"
int main(void)
{
    unsigned stay = ANY(1), round = 0;
again:
    round++;
    unsigned is_first = round == 1;
    if (round < 3 && stay != 1)
        goto again;
    CHECK(is_first == 0);
    return 0;
}
