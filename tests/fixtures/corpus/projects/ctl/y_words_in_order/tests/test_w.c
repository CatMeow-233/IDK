#include "w.h"
#include <string.h>
int main(void)
{
    struct w_input input = {"", {"", ""}, 0};
    return w_run(&input, "bc, a") != 1 || input.count != 2;
}
