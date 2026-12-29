#include "m.h"
#include "hall.h"

void set_hall(int rows, int columns)
{
    if (rows > 0 && rows < 100 && columns > 0 && columns < 100 && rows * columns <= MOST_SEATS) {
        seats = rows * columns;
    }
}
