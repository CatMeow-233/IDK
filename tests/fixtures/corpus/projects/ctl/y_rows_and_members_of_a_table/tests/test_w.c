#include "w.h"
int main(void)
{
    struct w_team team = {{{"Ada", 30}, {"Bob", 31}, {"Cy", 32}}, {"Ada", "Bob", "Cy"}, {1, 2}, "one for all", 1};
    return w_add(&team, "Eve") != 2;
}
