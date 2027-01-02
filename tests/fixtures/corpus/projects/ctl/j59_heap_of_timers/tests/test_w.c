#include <assert.h>
#include "w.h"
int main(void)
{
    struct w_timer timers[3] = {{7}, {3}, {5}};
    assert(w_first(timers) == &timers[1]);
    return 0;
}
