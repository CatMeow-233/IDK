#include "w.h"
int s_unused(int state)
{
    enum { S_IDLE, S_BUSY } held = state ? S_BUSY : S_IDLE;
    (void)held;
    return 4 - (int)sizeof(held);
}
