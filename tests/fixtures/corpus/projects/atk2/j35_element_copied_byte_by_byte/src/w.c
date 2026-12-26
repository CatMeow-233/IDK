#include "w.h"
int w_note(struct w_log *log, const int *reason)
{
    if (log == 0 || reason == 0)
        return -1;
    *log->last = *reason;
    log->used++;
    return 0;
}
