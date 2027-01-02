#include "m.h"

int main(void)
{
    const struct sensor sensor = {true, GOOD, 40};
    return load(&sensor) != 41;
}
