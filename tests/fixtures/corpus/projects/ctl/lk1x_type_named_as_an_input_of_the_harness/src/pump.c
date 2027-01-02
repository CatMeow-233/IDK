#include "m.h"

#define LARGEST 4087
#define STEP 61

int level;

static const int prices[LARGEST / STEP] = {5, 9, 12, 14, 15};

int pump(int minutes)
{
    int litres = level * minutes;
    return litres >= LARGEST ? 16 : prices[litres / STEP];
}
