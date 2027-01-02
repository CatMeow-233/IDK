#include <assert.h>
#include "w.h"
int main(void)
{
    static struct w_place home, away;
    w_hit(&home, &away, 0);
    assert(home.hits == 1 && away.hits == 0);
    return 0;
}
