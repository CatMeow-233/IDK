#include <assert.h>
#include "leanc.h"
#include "q.h"
int main(void)
{
    struct queue q;
    clear(&q);
    int a = nondet_int(), b = nondet_int(), o = 0;
    assert(push(&q, a) == 0 && push(&q, b) == 0);
    assert(index(&q, b) == (a == b ? 0 : 1));
    assert(pop(&q, &o) == 0 && o == a);
    LEANC_REACH("done");
    return 0;
}
