#include "w.h"
int w_note(struct w_log *log, int reason)
{
    *log->last = reason;
    log->used = 1;
    return 0;
}
