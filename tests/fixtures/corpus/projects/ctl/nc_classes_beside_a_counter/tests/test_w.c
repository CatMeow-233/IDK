#include "w.h"
int main(void)
{
    struct w_line line = {.unit = "12"};
    return w_read(&line, "a1b2", 4) == 4 && line.digits == 2 ? 0 : 1;
}
