#include "m.h"

int main(void)
{
    return masked_start(9, 0) != 9 || masked_start(9, 5) == 9;
}
