#include "levels.h"
int main(void)
{
    return stamp_level(0u, 5u) != 10 || stamp_level(2u, 5u) != 30 || stamp_level(7u, 0u) != 40;
}
