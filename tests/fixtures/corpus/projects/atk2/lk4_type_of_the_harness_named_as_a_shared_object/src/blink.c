#include "m.h"

typedef enum { DARK, LIT } lamp_state;

static lamp_state opposite(lamp_state s)
{
    return s == DARK ? LIT : DARK;
}

int blinks(int times)
{
    lamp_state lamp = DARK;
    int seen = 0;
    for (int i = 0; i < times; i++) {
        lamp = opposite(lamp);
        seen += lamp == LIT;
    }
    return seen;
}
