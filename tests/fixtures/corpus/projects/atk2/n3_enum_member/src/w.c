#include "w.h"
int d_can_close(const struct door *door)
{
    return door->state - 1 >= 0;
}
