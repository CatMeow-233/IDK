#include "w.h"
int p_shown(p_level level)
{
    return level > P_RESERVE ? level : P_RESERVE;
}
