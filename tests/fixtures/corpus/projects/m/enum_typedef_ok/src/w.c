#include "w.h"
v_level v_down(v_level level)
{
    int next = level - 1;
    if (next < 0) {
        return V_OFF;
    }
    return (v_level)next;
}
