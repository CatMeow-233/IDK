#include "m.h"
#include "blue.h"
#include "red.h"

static int green = 1;
int red;

int green_step(void)
{
    blue = 2;
    red = 3;
    return green + blue + red;
}
