#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    struct marks marks = {(int8_t)nondet_int(), (signed char)nondet_int(), (int16_t)nondet_int()};
    struct marks before = marks;
    int8_t mark = next_mark(&marks);
    LEANC_REACH("stepped");
    assert(mark == before.mark && marks.mark == (mark == 127 ? -128 : mark + 1));
    assert(marks.level == (before.level == -128 ? 127 : before.level - 1) && marks.rounds == (before.rounds == 32767 ? -32768 : before.rounds + 1));
    return 0;
}
