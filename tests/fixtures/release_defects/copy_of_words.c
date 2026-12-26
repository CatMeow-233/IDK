#include "defect.h"
#include <string.h>
int main(void)
{
    unsigned from[4] = {1, 1, 1, 1}, to[4] = {7, 7, 7, 7};
    size_t size = ANY(4);
    if (size > sizeof to)
        return 0;
    memcpy(to, from, size);
    CHECK(size != 4 || to[0] == 7);
    return 0;
}
