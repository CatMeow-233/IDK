#include "lamp.h"

typedef enum { DARK, LIT } level;

static level opposite(level s)
{
    return s == DARK ? LIT : DARK;
}

int blinks(int times)
{
    level lamp = DARK;
    int seen = 0;
    for (int i = 0; i < times; i++) {
        lamp = opposite(lamp);
        seen += lamp == LIT;
    }
    return seen;
}
