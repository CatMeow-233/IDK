#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char text[4] = {nondet_char(), nondet_char(), nondet_char(), 0};
    struct w_ring other, ring = {.next = &other};
    struct w_vector sum;
    unsigned seen = 0;
    ring.head = ring.tail = nondet_uint();
    unsigned n = w_run(&ring, text, &sum);
    LEANC_REACH("run");
    for (unsigned at = ring.tail; at != ring.head;) {
        const char *cell = &ring.cells[at++ % 4];
        assert(*cell != ' ' && *cell != 0);
        seen++;
    }
    assert(seen == n && n <= 3 && other.next == &ring && other.before == &ring);
    assert(n != 2 || sum.y == ring.last[0].y + ring.last[1].y);
    return 0;
}
