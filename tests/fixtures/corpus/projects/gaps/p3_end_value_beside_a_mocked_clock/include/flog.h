#ifndef FLOG_H
#define FLOG_H
#define _POSIX_C_SOURCE 200809L
#include <time.h>
int flog2(unsigned x);
int is_late(void);
extern int _end;
#define FLOG_BIAS (_end - 5)
static inline long port_seconds(void)
{
    struct timespec now = {0, 0};
    return clock_gettime(CLOCK_MONOTONIC, &now) == 0 ? now.tv_sec : 0;
}
#endif
