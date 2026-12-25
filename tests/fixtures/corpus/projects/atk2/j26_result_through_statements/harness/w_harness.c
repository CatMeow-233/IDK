#include <assert.h>
#include <stdbool.h>
#include "leanc.h"
#include "w.h"
static bool marks(int *from, int count)
{
    bool wrong = false;
    for (int i = 0; i < count; i++)
        wrong |= __builtin_add_overflow(0, 1, ({ int *at = from + i; at; }));
    return !wrong;
}
int main(void)
{
    static struct w_table table;
    int count = nondet_int();
    int *from;
    LEANC_ASSUME(count >= 0 && count <= 3);
    LEANC_ASSUME(from == &table.cells[0] || from == &table.cells[1]);
    LEANC_ASSUME(marks(from, count));
    int marked = w_marked(&table);
    LEANC_REACH("called");
    assert(marked <= count && marked != 2);
    return 0;
}
