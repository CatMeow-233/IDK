#include "w.h"
int w_note(struct w_log *log, int reason)
{
    if (log == NULL)
        return -1;
    *log->last = reason;
    log->used++;
    return 0;
}
