#include "w.h"
int w_pick(int sensor)
{
    static const int table[4] = {1, 2, 3, 4};
    if (w_level(sensor) < 0 || w_level(sensor) >= 4) {
        return 0;
    }
    int at = w_level(sensor);
    return table[at];
}
