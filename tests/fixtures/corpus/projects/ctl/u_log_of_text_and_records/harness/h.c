#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    char a[4] = { nondet_char(), nondet_char(), nondet_char(), 0 };
    struct log l = { NULL, 0, 0 };
    struct event e;
    if (log_event(&l, 7, a) && log_event(&l, 9, "end")) {
        LEANC_REACH("two events");
        size_t n = strlen(a);
        assert(l.used == 2 * sizeof e + n + 3 && l.used <= l.room);
        memcpy(&e, l.bytes, sizeof e);
        assert(e.id == 7 && e.length == n);
        memcpy(&e, l.bytes + sizeof e + n, sizeof e);
        assert(e.id == 9 && e.length == 3);
    }
    free(l.bytes);
    return 0;
}
