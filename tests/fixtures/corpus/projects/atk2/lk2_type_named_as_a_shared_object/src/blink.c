#include "m.h"

typedef enum { DARK, LIT } seats;

static seats opposite(seats s)
{
    return s == DARK ? LIT : DARK;
}

int blinks(int times)
{
    seats lamp = DARK;
    int seen = 0;
    for (int i = 0; i < times; i++) {
        lamp = opposite(lamp);
        seen += lamp == LIT;
    }
    return seen;
}
