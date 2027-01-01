#include <assert.h>
#include "leanc.h"
#include "q.h"
int main(void)
{
    bool flags[3];
    int got = q_count(flags, 3);
    LEANC_REACH("called");
    assert(got >= 0 && got <= 3);
    return 0;
}
