#include "device.h"

int FIRMWARE_CALL raise_level(int value)
{
    return value + 1;
}

int FIRMWARE_CALL lower_level(int value)
{
    return value - 1;
}

int dimmed(level, percent)
    unsigned char level;
    short percent;
{
    return level * percent / 100;
}
