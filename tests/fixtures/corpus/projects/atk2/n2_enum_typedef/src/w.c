#include "w.h"
v_level v_down(v_level level)
{
    level = level - 1;
    if (level < 0) {
        level = V_OFF;
    }
    return level;
}
