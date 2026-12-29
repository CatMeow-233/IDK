#include "area.h"

int is_full(long rows, long seats, long doors, long lamps, long exits, long stairs, long floors, struct hall hall)
{
    return rows + seats + doors + lamps + exits + stairs + floors == 7 && hall.area == 4087;
}
