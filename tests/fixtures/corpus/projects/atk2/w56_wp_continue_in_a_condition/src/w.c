#include "w.h"
int w_filled(int level, int busy)
{
    /*@ loop invariant 0 <= i <= 1 && 0 <= level <= 10;
        loop invariant i == 0 ==> level == \at(level, Pre) && busy == \at(busy, Pre);
        loop invariant i == 1 ==> level == (\at(busy, Pre) ? \at(level, Pre) : 10);
        loop assigns i, level, busy;
        loop variant 1 - i; */
    for (int i = 0; i < 1; i++) {
        /*@ loop invariant 0 <= level <= 10;
            loop invariant busy == \at(busy, Pre) && level == \at(level, Pre) || \at(busy, Pre) == 0 && -10 <= busy <= 0 && busy == \at(level, Pre) - level;
            loop assigns level, busy;
            loop variant 10 - level; */
        while (({ if (busy-- == 1) continue; level < 10; }))
            level++;
    }
    return level;
}
