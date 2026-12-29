#include "area.h"

int FIRMWARE_CALL is_full(int width, int depth)
{
    return (double)width * depth == 4087.0;
}
