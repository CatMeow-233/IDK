#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    const char *names[2] = {"a", "bc"};
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 2);
    size_t total = w_total(names, count);
    LEANC_REACH("called");
    assert(total == (count == 2 ? 3 : count));
    return 0;
}
