#include "m.h"

unsigned load(const struct sensor *sensor)
{
    return sensor->percent + sensor->valid;
}
