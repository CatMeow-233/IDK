#include <assert.h>
#include "w.h"
int main(void)
{
    int note = 0, reason = 3;
    struct w_log log = {&note, 0};
    assert(w_note(&log, &reason) == 0 && note == 4 && log.used == 1);
    return 0;
}
