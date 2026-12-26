#include "w.h"
#include <string.h>
int w_note(struct w_log *log, const int *reason)
{
    if (log == 0 || reason == 0)
        return -1;
    if (log->last)
        *log->last = *reason;
    memset(&log->last, 0, (log->used == 7) * sizeof *log->last);
    log->used++;
    if (log->last)
        *log->last += 1;
    return 0;
}
