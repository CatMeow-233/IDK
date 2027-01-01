#include <assert.h>
#include "leanc.h"
#include "m.h"
static int read_level(struct dev *d) { return d->level; }
static const struct dev_ops level_ops = { read_level };
int main(void)
{
    struct dev d = { nondet_bool() ? &level_ops : 0, nondet_int() };
    struct dev *arg = nondet_bool() ? &d : 0;
    int r = dev_read(arg);
    LEANC_REACH("called");
    assert(r == (arg && d.ops ? d.level : -1));
    return 0;
}
