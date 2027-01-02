#include "light.h"

int main(void)
{
    return light(9, 2) != 6 || light(9, -1) != 3;
}
