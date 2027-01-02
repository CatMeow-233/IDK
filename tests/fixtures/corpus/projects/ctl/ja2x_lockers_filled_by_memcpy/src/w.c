#include "w.h"
#include <string.h>
int locker_add(struct locker *lockers, const struct locker *locker)
{
    unsigned at = locker->number % LOCKERS;
    if (lockers[at].number != 0)
        return -1;
    memcpy(&lockers[at], locker, sizeof *locker);
    return (int)at;
}
int locker_open(struct locker *lockers, unsigned number, int pin)
{
    struct locker *locker = &lockers[number % LOCKERS];
    if (locker->number != number || locker->pin != pin || locker->blocked)
        return 0;
    *locker->opened = 1;
    return 1;
}
