#include <assert.h>
#include "leanc.h"
#include "w.h"
static char left[8], right[8];
int main(void)
{
    int one = w_same(left, 8, right);
    int other = w_same(right, 8, left);
    LEANC_REACH("called");
    assert(!one && !other);
    return 0;
}
