#include "m.h"

const int limits[3] = {30, 50, 100};

int main(void)
{
    return allowed(120) != 0 || allowed(80) != 1;
}
