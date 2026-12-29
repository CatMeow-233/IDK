#include "hall.h"

struct hall {
    long area;
    long unused[3];
};
int is_full(long rows, long seats, long doors, long lamps, long exits, long stairs, long floors, struct hall hall);

int is_full_size(unsigned width, unsigned depth)
{
    struct hall hall = {(long)width * depth, {0, 0, 0}};
    return is_full(1, 1, 1, 1, 1, 1, 1, hall);
}
