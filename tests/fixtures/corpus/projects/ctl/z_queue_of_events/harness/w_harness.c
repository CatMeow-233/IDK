#include <assert.h>
#include "leanc.h"
#include "w.h"

int main(void)
{
    struct queue q = {.used = 0};
    struct event e;
    bool ok = w_push(&q, &e) && w_push(&q, &e);
    LEANC_REACH("called");
    assert(ok && q.used == 2);
    assert(w_pressed(&q) <= 2);
    return 0;
}
