#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    const char *names[3] = {"ab", "c", "def"};
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 3);
    size_t longest = w_longest(names, count);
    LEANC_REACH("called");
    assert(longest == 0 || longest == (count == 3 ? 3 : 2));
    return 0;
}
