#include <assert.h>
#include "w.h"
int main(void)
{
    int cell = 0;
    struct w_log log = {&cell, 0};
    assert(w_note(&log, 3) == 0 && cell == 3 && log.used == 1);
    return 0;
}
