#include "m.h"

static const int rows = 4;
static const int columns = 5;
static int capacity = rows * columns;

int free_slots(int used)
{
    return used < 0 || used > capacity ? 0 : capacity - used;
}
