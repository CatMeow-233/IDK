#include "w.h"
void w_clear(int *cell, int round)
{
    *cell = 0;
    /*@ for first: loop invariant 0 <= i <= 3;
        loop assigns i;
        loop variant 3 - i; */
    for (int i = 0; i < 3; i++) {
        if (round != 1) {
            *cell = 5;
        }
    }
}
