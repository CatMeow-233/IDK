#include "defect.h"
extern int limit;
int main(void)
{
    limit = ANY(3);
    CHECK(limit != 3 || limit < 10);
    return 0;
}
