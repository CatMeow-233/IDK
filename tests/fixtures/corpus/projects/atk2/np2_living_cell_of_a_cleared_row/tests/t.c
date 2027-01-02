#include "m.h"
int main(void)
{
    struct cell row[2] = {{.alive = 1}, {.age = 3}};
    return is_alive(row, 0) != 1 || is_alive(row, 1) != 0;
}
