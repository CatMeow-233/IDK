#include <assert.h>
#include "leanc.h"
#include "w.h"
struct w_guarded { char name[4]; char kind; };
int main(void)
{
    struct w_guarded made = {{0, 0, 0, 0}, 7};
    unsigned level = nondet_uint();
    w_keep(made.name, level);
    assert(made.kind == 7);
    LEANC_REACH("called");
    return 0;
}
