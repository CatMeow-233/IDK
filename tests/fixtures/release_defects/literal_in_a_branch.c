#include "defect.h"
int main(void)
{
    const unsigned one = 1;
    const unsigned *kept = &one;
    if (ANY(5) == 5)
        kept = (const unsigned[]){1, 2};
    CHECK(*kept == 1);
    return 0;
}
