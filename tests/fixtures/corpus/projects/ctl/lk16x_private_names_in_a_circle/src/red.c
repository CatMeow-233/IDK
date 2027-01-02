#include "m.h"
#include "green.h"
#include "blue.h"

static int red = 1;
int blue;

int red_step(void)
{
    green = 2;
    blue = 3;
    return red + green + blue;
}

int all_steps(int rounds)
{
    int sum = 0;
    for (int i = 0; i < rounds; i++) {
        sum += red_step();
        sum += green_step();
        sum += blue_step();
    }
    return sum;
}
