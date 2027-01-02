#include "m.h"
int main(void)
{
    const struct cell row[2] = {{.alive = 1}, {.age = 2}};
    return count_alive(row, 2) != 1;
}
