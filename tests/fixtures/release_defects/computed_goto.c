#include "defect.h"
int main(void)
{
    unsigned taken = 0;
    goto *(taken++ ? &&last : &&first);
first:
last:
    CHECK(taken == 0);
    return 0;
}
