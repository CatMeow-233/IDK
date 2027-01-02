#include "m.h"

int main(void)
{
    struct tank tank = {8.0f};
    return share_of(&tank) != 2.0f;
}
