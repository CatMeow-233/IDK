#include <assert.h>
#include "w.h"
int main(void)
{
    int table[2] = {7, 7}, note = 0, reason = 3;
    struct w_log log = {&note, 0};
    union w_slot slot = {&table[1]};
    w_clear(&log, &reason, &slot, table, 0);
    assert(table[0] == 7 && table[1] == 0 && note == 3);
    return 0;
}
