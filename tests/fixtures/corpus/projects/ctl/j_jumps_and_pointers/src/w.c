#include "w.h"
static const struct w_log *w_open(const struct w_log *log, const int **first)
{
    if (log == 0 || log->count <= 0)
        return 0;
    *first = &log->readings[0];
    return log;
}
int w_peak(const struct w_log *log, int mode)
{
    const int *first;
    int peak = -1;
    if (w_open(log, &first) == 0)
        goto done;
    const int *end = &log->readings[log->count];
    for (const int *at = first; at != end; at++)
        if (*at > peak)
            peak = *at;
done:
    switch (mode) {
        int offset;
    case 0:
        offset = 0;
        return peak + offset;
    case 1:;
        int twice = peak;
        return twice;
    default:
        return peak;
    }
}
