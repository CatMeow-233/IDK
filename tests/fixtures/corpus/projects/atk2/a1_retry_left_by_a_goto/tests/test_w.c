#include "w.h"
int main(void)
{
    struct w_line line = {{0, 1}, 7};
    unsigned level = 0;
    return w_fetch(&line, &level) != 0 || level != 7;
}
