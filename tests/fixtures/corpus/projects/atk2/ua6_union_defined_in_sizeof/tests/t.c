#include "m.h"

int main(void)
{
    uint32_t number = 0;
    number_set(&number, 7);
    return number != 7;
}
