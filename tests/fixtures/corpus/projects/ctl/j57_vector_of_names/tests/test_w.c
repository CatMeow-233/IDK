#include <assert.h>
#include "w.h"
int main(void)
{
    const char *names[3] = {"ab", "c", "def"};
    assert(w_longest(names, 0) == 0 && w_longest(names, 2) == 2 && w_longest(names, 3) == 3);
    return 0;
}
