#include "defect.h"
_Bool is_set(unsigned flags);
int main(void)
{
    unsigned flags = ANY(4);
    int seen = is_set(flags) ? 1 : 0;
    CHECK(seen == ((flags & 4) != 0));
    return 0;
}
