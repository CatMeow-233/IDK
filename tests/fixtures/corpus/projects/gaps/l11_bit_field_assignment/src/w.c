#include "w.h"
struct w_state { unsigned level : 3; };
int w_is_low(unsigned level)
{
    struct w_state state;
    return (state.level = level & 7u) - 3 < 0;
}
