#include "w.h"
int w_pick(double level)
{
    static const int table[4] = {1, 2, 3, 4};
    if (!(level >= 0.0 && level < 4.0)) {
        return 0;
    }
    return table[(int)level];
}
