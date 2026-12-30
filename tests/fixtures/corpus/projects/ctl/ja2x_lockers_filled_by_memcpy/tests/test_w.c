#include "w.h"
int main(void)
{
    int opened = 0;
    struct locker lockers[LOCKERS] = {{0}}, locker = {13, 7, 0, &opened};
    return locker_add(lockers, &locker) == 5 && locker_open(lockers, 13, 6) == 0 && locker_open(lockers, 13, 7) == 1 && opened == 1 ? 0 : 1;
}
