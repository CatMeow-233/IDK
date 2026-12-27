#include "m.h"

int main(void)
{
    struct sensor sensor = {true, GOOD, 0};
    return weight(&sensor, 0.75) != 1.5f || sensor.percent != 75;
}
