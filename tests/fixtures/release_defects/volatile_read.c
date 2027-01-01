#include "defect.h"
#ifdef __CPROVER__
static volatile unsigned ready;
#else
static unsigned reads;
#define ready (reads++)
#endif
int main(void)
{
    if (ready == 0)
        CHECK(ready == 0);
    return 0;
}
