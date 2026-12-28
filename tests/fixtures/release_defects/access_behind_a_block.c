#include "defect.h"
int main(void)
{
    const unsigned *read;
    unsigned level = ANY(5), first;
    {
        unsigned own[2] = {level, 1};
        read = own;
        first = read[1];
    }
    (void)read[1];
    CHECK(first == 1);
    return 0;
}
