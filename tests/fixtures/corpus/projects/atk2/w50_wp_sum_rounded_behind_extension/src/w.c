#include "w.h"
int w_later(float ticks)
{
    return (int)__extension__(ticks + 64.0f);
}
