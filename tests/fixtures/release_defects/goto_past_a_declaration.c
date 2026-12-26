#include "defect.h"
int main(void)
{
    unsigned skip = ANY(1), round = 0;
    while (round < 2) {
        if (round == 1 && skip == 1)
            goto in;
        unsigned step = 5;
    in:
        CHECK(step == 5);
        step = 7;
        round++;
    }
    return 0;
}
