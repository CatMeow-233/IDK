#include "m.h"
#include "hall.h"

int seats;

static const int classes[MOST_SEATS / SMALL] = {1, 2, 3, 4};

int price_class(void)
{
    return classes[seats / SMALL];
}
