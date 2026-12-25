#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    struct list l = { { 0, 1 }, 0 };
    struct node n = { 0, 2 };
    l.tail = &l.first;
    struct list *arg = nondet_bool() ? &l : 0;
    int rc = list_append(arg, &n);
    LEANC_REACH("called");
    if (arg == 0) assert(rc == -1 && l.first.next == 0);
    else assert(rc == 0 && l.first.next == &n && l.tail == &n);
    return 0;
}
