#include <assert.h>
#include "leanc.h"
#include "w.h"
static void draw(unsigned *drawn, unsigned tries, int more)
{
    do {
        if (tries == 0)
            return;
        tries--;
    } while (more);
    *drawn = nondet_uint();
}
int main(void)
{
    unsigned drawn = 3;
    draw(&drawn, 1, nondet_int());
    unsigned level = w_level(drawn);
    LEANC_REACH("called");
    assert(level == drawn);
    return 0;
}
