#include "defect.h"
static const int levels[2] = {1, 2};
int main(void)
{
    int *level = (int *)levels;
    *level = ANY(3);
    CHECK(levels[1] == 2);
    return 0;
}
