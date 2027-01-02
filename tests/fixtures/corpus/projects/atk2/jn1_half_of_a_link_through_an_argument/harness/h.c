#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    struct node last = {"", 2, 0}, first = {"", 1, &last};
    size_t n = nondet_size_t();
    name_node(&last, "abcdef", n < 6 ? n : 6);
    int wipe = nondet_bool();
    int r = cleared(&first, wipe);
    LEANC_REACH("called");
    assert(r == 3);
    return 0;
}
