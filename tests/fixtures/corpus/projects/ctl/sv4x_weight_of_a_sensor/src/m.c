#include "m.h"

float weight(struct sensor *sensor, double share)
{
    struct sensor full = {.valid = sensor->valid, .quality = sensor->quality, .percent = share * 100.0};
    full.percent += 0.5;
    *sensor = full;
    double sum = 0.5 < full.valid;
    sum += full.valid;
    return sum * 0.25f + full.quality * 0.5f;
}
