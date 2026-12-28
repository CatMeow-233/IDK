#include "m.h"

int main(void)
{
    return free_slots(3) != 17 || free_slots(21) != 0;
}
