#include "w.h"
int w_due(unsigned short event, unsigned short next, unsigned short old)
{
    return vring_need_event(event, next, old);
}
