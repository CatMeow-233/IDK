#include <assert.h>
#include "leanc.h"
#include "q.h"
int main(void)
{
    struct q_node one = {0, 0, nondet_int()}, two = {0, 0, nondet_int()};
    struct q_list own = {&one, &one, 1}, *list = nondet_bool() ? &own : 0;
    int got = q_append(list, &two);
    LEANC_REACH("called");
    assert(got == -1 || (own.last == &two && one.right == &two && own.count == 2));
    return 0;
}
