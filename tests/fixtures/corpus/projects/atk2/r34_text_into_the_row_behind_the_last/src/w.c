#include "w.h"
#include <stdio.h>
int w_add(struct w_log *log, const char *text)
{
    if (log->used > W_LINES) {
        return -1;
    }
    snprintf(log->lines[log->used], sizeof log->lines[0], "%s", text);
    log->used++;
    return log->used;
}
