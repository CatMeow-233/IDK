#include "defect.h"
int main(void)
{
    unsigned left = ANY(3) | 1;
    CHECK(-left != 0);
    return 0;
}
