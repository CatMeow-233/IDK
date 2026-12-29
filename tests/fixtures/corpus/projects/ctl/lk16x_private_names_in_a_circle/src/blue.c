#include "m.h"
#include "red.h"
#include "green.h"

static int blue = 1;
int green;

int blue_step(void)
{
    red = 2;
    green = 3;
    return blue + red + green;
}
