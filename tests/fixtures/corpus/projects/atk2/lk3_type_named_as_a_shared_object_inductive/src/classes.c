#include "m.h"
#include "hall.h"

int seats;

static const int classes[MOST_SEATS / SMALL] = {1, 2, 3, 4};

int price_class(void)
{
    return classes[seats / SMALL];
}

int hall_price(int rows, int columns, int times)
{
    seats = 0;
    set_hall(rows, columns);
    return blinks(times) >= 0 ? price_class() : 0;
}
